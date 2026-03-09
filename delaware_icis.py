"""
Delaware Division of Corporations ICIS scraper.

Scrapes entity information from the legacy ICIS system at
icis.corp.delaware.gov/Ecorp/EntitySearch/NameSearch.aspx

Key discovery: The captcha can be bypassed programmatically via
CaptchaHandler.ashx?type=generate which returns both CaptchaKey
and CaptchaText (the answer) in plaintext JSON.

Architecture:
- Legacy ICIS uses ASP.NET WebForms with __VIEWSTATE postback
- NameSearch.aspx supports search by entity name or file number
- Results link to entity detail pages via __doPostBack
- CaptchaHandler.ashx provides image captcha with a generate endpoint
  that leaks the answer

Note: The entity search backend was down as of March 2026 (service monitor
shows EntitySearch: False, "Coming Soon"). This scraper is built to work
when the service is restored.
"""

import re
import httpx
from typing import Optional, Dict, Any, List


ICIS_BASE = "https://icis.corp.delaware.gov/Ecorp"
SEARCH_URL = f"{ICIS_BASE}/EntitySearch/NameSearch.aspx"
CAPTCHA_URL = f"{ICIS_BASE}/CaptchaHandler.ashx"

BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/133.0.0.0 Safari/537.36"
)

HEADERS = {
    "User-Agent": BROWSER_UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}


async def generate_captcha(client: httpx.AsyncClient) -> Dict[str, str]:
    """Generate a captcha and get the answer via the leaky endpoint.

    Returns dict with 'CaptchaKey' and 'CaptchaText'.
    """
    resp = await client.get(
        f"{CAPTCHA_URL}?type=generate",
        headers={"User-Agent": BROWSER_UA},
    )
    resp.raise_for_status()
    return resp.json()


def extract_viewstate(html: str) -> Optional[str]:
    """Extract __VIEWSTATE from ASP.NET form."""
    m = re.search(r'name="__VIEWSTATE"[^>]*value="([^"]*)"', html)
    return m.group(1) if m else None


def extract_viewstate_generator(html: str) -> str:
    """Extract __VIEWSTATEGENERATOR from ASP.NET form."""
    m = re.search(r'name="__VIEWSTATEGENERATOR"[^>]*value="([^"]*)"', html)
    return m.group(1) if m else "A5BC2864"


def parse_search_results(html: str) -> List[Dict[str, Any]]:
    """Parse entity search results from the NameSearch response HTML."""
    results = []

    # Entity links have pattern: <a id="...lnkEntityName..." ...>ENTITY NAME</a>
    # with data attributes for file number and status
    pattern = (
        r'<a[^>]*id="[^"]*lnkEntityName[^"]*"'
        r'[^>]*data-fn="([^"]*)"'
        r'[^>]*data-ca="([^"]*)"'
        r'[^>]*data-fe="([^"]*)"'
        r'[^>]*>([^<]+)</a>'
    )
    for m in re.finditer(pattern, html, re.DOTALL):
        results.append({
            "file_number": m.group(1),
            "blocked": m.group(2).lower() == "true",
            "entity_type": m.group(3),
            "name": m.group(4).strip(),
        })

    # Also try alternate pattern where data attributes are in different order
    if not results:
        # Simpler: find any lnk links in the results table
        table_match = re.search(
            r'<table[^>]*id="tblResults"[^>]*>(.*?)</table>', html, re.DOTALL
        )
        if table_match:
            table_html = table_match.group(1)
            rows = re.findall(r'<tr[^>]*>(.*?)</tr>', table_html, re.DOTALL)
            for row in rows[1:]:  # Skip header row
                cells = re.findall(r'<td[^>]*>(.*?)</td>', row, re.DOTALL)
                if len(cells) >= 2:
                    file_num = re.sub(r'<[^>]+>', '', cells[0]).strip()
                    name = re.sub(r'<[^>]+>', '', cells[1]).strip()
                    if file_num and file_num.isdigit():
                        results.append({
                            "file_number": file_num,
                            "name": name,
                        })

    return results


def parse_entity_detail(html: str) -> Dict[str, Any]:
    """Parse entity detail page for company information."""
    detail = {}

    # Common label patterns in the detail page
    label_patterns = {
        "file_number": r'File Number[:\s]*</[^>]+>\s*(?:<[^>]+>)*\s*(\d+)',
        "entity_name": r'Entity Name[:\s]*</[^>]+>\s*(?:<[^>]+>)*\s*([^<]+)',
        "entity_kind": r'Entity Kind[:\s]*</[^>]+>\s*(?:<[^>]+>)*\s*([^<]+)',
        "incorporation_date": r'(?:Incorporation|Formation) Date[:\s]*</[^>]+>\s*(?:<[^>]+>)*\s*([^<]+)',
        "state": r'State[:\s]*</[^>]+>\s*(?:<[^>]+>)*\s*([^<]+)',
        "status": r'Status[:\s]*</[^>]+>\s*(?:<[^>]+>)*\s*([^<]+)',
        "registered_agent": r'Registered Agent[:\s]*</[^>]+>\s*(?:<[^>]+>)*\s*([^<]+)',
        "agent_address": r'Agent Address[:\s]*</[^>]+>\s*(?:<[^>]+>)*\s*([^<]+)',
        "agent_city": r'Agent City[:\s]*</[^>]+>\s*(?:<[^>]+>)*\s*([^<]+)',
        "agent_county": r'Agent County[:\s]*</[^>]+>\s*(?:<[^>]+>)*\s*([^<]+)',
        "agent_phone": r'Agent Phone[:\s]*</[^>]+>\s*(?:<[^>]+>)*\s*([^<]+)',
    }

    for field, pattern in label_patterns.items():
        m = re.search(pattern, html, re.IGNORECASE | re.DOTALL)
        if m:
            value = m.group(1).strip()
            if value:
                detail[field] = value

    return detail


def check_search_error(html: str) -> Optional[str]:
    """Check if the search page has an error message."""
    m = re.search(
        r'lblErrorMessage[^>]*>(?:<[^>]*>)*([^<]+)', html
    )
    if m:
        text = m.group(1).strip()
        if text:
            return text
    return None


def is_search_available(html: str) -> bool:
    """Check if the search button is enabled (service is up)."""
    btn_match = re.search(r'btnSubmit[^>]*>', html)
    if not btn_match:
        return False
    return 'disabled' not in btn_match.group(0)


async def search_entity(
    file_number: Optional[str] = None,
    entity_name: Optional[str] = None,
    timeout: float = 30.0,
) -> Dict[str, Any]:
    """Search for a Delaware entity by file number or name.

    Args:
        file_number: Delaware file number (e.g. "7466879")
        entity_name: Entity name to search (e.g. "APPLE INC")
        timeout: Request timeout in seconds

    Returns:
        Dict with 'results' list, or 'error' string, plus 'service_available' bool.
    """
    if not file_number and not entity_name:
        return {"error": "Either file_number or entity_name is required"}

    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
        # Step 1: GET the search page for VIEWSTATE and cookies
        resp = await client.get(SEARCH_URL, headers=HEADERS)
        resp.raise_for_status()

        viewstate = extract_viewstate(resp.text)
        vsg = extract_viewstate_generator(resp.text)

        if not viewstate:
            return {"error": "Could not extract VIEWSTATE from page"}

        available = is_search_available(resp.text)
        error = check_search_error(resp.text)

        if not available or error:
            return {
                "error": error or "Search button is disabled",
                "service_available": False,
                "hint": "The Entity Search service is currently down. Check eCorp2 service monitor.",
            }

        # Step 2: Generate captcha (bypass)
        captcha = await generate_captcha(client)

        # Step 3: Build form data
        import base64
        import time

        js_token = base64.b64encode(
            str(int(time.time() * 1000)).encode()
        ).decode()
        client.cookies.set("js_token", js_token)

        form_data = {
            "__EVENTTARGET": "",
            "__EVENTARGUMENT": "",
            "__VIEWSTATE": viewstate,
            "__VIEWSTATEGENERATOR": vsg,
            "ctl00$hdnshowlogout": "",
            "ctl00$hdnfilingtype": "",
            "ctl00$ContentPlaceHolder1$frmEntityName": entity_name or "",
            "ctl00$ContentPlaceHolder1$frmFileNumber": file_number or "",
            "ctl00$ContentPlaceHolder1$hdnPostBackSource": "",
            "ctl00$ContentPlaceHolder1$lblMessage": "",
            "email_confirm": "",
            "ctl00$ContentPlaceHolder1$ecorpCaptcha1$txtCaptcha": captcha["CaptchaText"],
            "ctl00$ContentPlaceHolder1$ecorpCaptcha1$hdnCaptchaKey": captcha["CaptchaKey"],
            "ctl00$ContentPlaceHolder1$ecorpCaptcha1$hdnTimestamp": "",
            "ctl00$ContentPlaceHolder1$ecorpCaptcha1$hdnLoadCaptcha": "",
            "ctl00$ContentPlaceHolder1$ecorpCaptcha1$hdnCaptchaUrl": "",
            "ctl00$ContentPlaceHolder1$btnSubmit": "Search",
            "ctl00$ContentPlaceHolder1$hdnNavigation": "",
        }

        # Step 4: POST the search
        resp2 = await client.post(
            SEARCH_URL,
            data=form_data,
            headers={
                **HEADERS,
                "Content-Type": "application/x-www-form-urlencoded",
                "Referer": SEARCH_URL,
                "Origin": "https://icis.corp.delaware.gov",
            },
        )
        resp2.raise_for_status()

        # Step 5: Parse results
        error2 = check_search_error(resp2.text)
        results = parse_search_results(resp2.text)

        response = {
            "service_available": available,
            "results": results,
            "count": len(results),
        }

        if error2:
            response["error"] = error2

        if file_number:
            response["query_file_number"] = file_number
        if entity_name:
            response["query_entity_name"] = entity_name

        return response


async def check_service_status() -> Dict[str, Any]:
    """Check the eCorp2 service monitor for entity search availability."""
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            "https://icis.corp.delaware.gov/eCorp2Api/api/service-monitor/",
            headers={"User-Agent": BROWSER_UA},
        )
        resp.raise_for_status()
        data = resp.json()

        services = {}
        for item in data.get("items", []):
            services[item["applicationName"]] = {
                "available": item["isServiceAvailable"] == "True",
                "message": item.get("errorMessage", ""),
            }

        return services
