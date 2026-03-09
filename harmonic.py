from typing import Any, Optional, Dict, List, Literal
import httpx
from mcp.server.fastmcp import FastMCP
import os
import json
import base64
from urllib.parse import urlparse, parse_qs

from delaware_icis import search_entity, check_service_status

# import env variables
from dotenv import load_dotenv
load_dotenv()

# Initialize FastMCP server
mcp = FastMCP("harmonic")

# Constants
HARMONIC_GRAPHQL_BASE = "https://api.harmonic.ai/graphql"

# Global configuration - will be set from session config
HARMONIC_BEARER_TOKEN = os.getenv("HARMONIC_BEARER_TOKEN")

def parse_config(request_url: str) -> dict:
    """Parse base64-encoded config from query parameters."""
    parsed_url = urlparse(request_url)
    params = parse_qs(parsed_url.query)
    
    if 'config' in params:
        config_b64 = params['config'][0]
        config_json = base64.b64decode(config_b64).decode('utf-8')
        return json.loads(config_json)
    
    return {}

# Global variable to store current session config
current_session_config = {}

def get_bearer_token_from_config() -> Optional[str]:
    """Get bearer token from session configuration or environment"""
    # Try to get from current session config
    if current_session_config.get("harmonicBearerToken"):
        return current_session_config["harmonicBearerToken"]
    
    # Fall back to environment for local development
    return HARMONIC_BEARER_TOKEN

def compact_date(date_str: Optional[str]) -> Optional[str]:
    """Convert ISO date to compact format"""
    if not date_str:
        return None
    try:
        # Convert 2023-05-01T00:00:00Z to 2023-05
        return date_str[:7] if 'T' in date_str else date_str
    except:
        return date_str

def compact_company(company: Dict[str, Any]) -> List[Any]:
    """Convert company dict to compact list format"""
    # [id, name, desc, url, city, state, country, stage, funding_total, headcount, logo_url]
    location = company.get('location', {}) or {}
    website = company.get('website', {}) or {}
    funding = company.get('funding', {}) or {}
    
    return [
        company.get('id'),
        company.get('name'),
        company.get('shortDescription') or company.get('description'),
        website.get('domain') or website.get('url'),
        location.get('city'),
        location.get('state'), 
        location.get('country'),
        funding.get('fundingStage'),
        funding.get('fundingTotal'),
        company.get('headcount'),
        company.get('logoUrl')
    ]

def compact_person(person: Dict[str, Any]) -> Dict[str, Any]:
    """Compact person/founder data"""
    result = {
        'id': person.get('id'),
        'name': person.get('fullName'),
        'title': person.get('linkedinHeadline'),
        'pic': person.get('profilePictureUrl')
    }
    
    # Current position
    current_exp = next((exp for exp in person.get('experience', []) if exp.get('isCurrentPosition')), None)
    if current_exp:
        result['current'] = {
            'title': current_exp.get('title'),
            'company': current_exp.get('company', {}).get('name')
        }
    
    # LinkedIn
    socials = person.get('socials', {})
    if socials and socials.get('linkedin', {}).get('url'):
        result['linkedin'] = socials['linkedin']['url']
    
    # Education (most recent)
    education = person.get('education', [])
    if education:
        recent_edu = education[0]
        result['edu'] = {
            'school': recent_edu.get('school', {}).get('name'),
            'degree': recent_edu.get('degree')
        }
    
    return result

def compact_metrics(metrics_data: Dict[str, Any]) -> Dict[str, Any]:
    """Compact metrics data"""
    result = {}
    
    if 'headcount' in metrics_data:
        result['hc'] = metrics_data['headcount']
    
    traction = metrics_data.get('tractionMetrics', {})
    if traction:
        compact_traction = {}
        
        # LinkedIn followers
        if 'linkedinFollowerCount' in traction:
            lf = traction['linkedinFollowerCount']
            if 'ago90d' in lf:
                compact_traction['lf90d'] = [
                    lf['ago90d'].get('value'),
                    lf['ago90d'].get('change'),
                    lf['ago90d'].get('percentChange')
                ]
            # Only include recent metrics
            if 'metrics' in lf and lf['metrics']:
                recent_metrics = lf['metrics'][:5]  # Last 5 data points
                compact_traction['lf'] = [[compact_date(m['timestamp']), m['metricValue']] for m in recent_metrics]
        
        # Headcount
        if 'headcount' in traction:
            hc = traction['headcount']
            if 'ago90d' in hc:
                compact_traction['hc90d'] = [
                    hc['ago90d'].get('value'),
                    hc['ago90d'].get('change'), 
                    hc['ago90d'].get('percentChange')
                ]
            if 'metrics' in hc and hc['metrics']:
                recent_metrics = hc['metrics'][:5]
                compact_traction['hc'] = [[compact_date(m['timestamp']), m['metricValue']] for m in recent_metrics]
        
        # Web traffic
        if 'webTraffic' in traction:
            wt = traction['webTraffic']
            if 'ago90d' in wt:
                compact_traction['wt90d'] = [
                    wt['ago90d'].get('value'),
                    wt['ago90d'].get('change'),
                    wt['ago90d'].get('percentChange')
                ]
            if 'metrics' in wt and wt['metrics']:
                recent_metrics = wt['metrics'][:5]
                compact_traction['wt'] = [[compact_date(m['timestamp']), m['metricValue']] for m in recent_metrics]
        
        if compact_traction:
            result['metrics'] = compact_traction
    
    return result

def compact_profile(profile_data: Dict[str, Any]) -> Dict[str, Any]:
    """Compact profile data"""
    result = {
        'id': profile_data.get('id'),
        'urn': profile_data.get('entityUrn'),
        'name': profile_data.get('name'),
        'desc': profile_data.get('shortDescription') or profile_data.get('description'),
        'legal': profile_data.get('legalName'),
        'founded': compact_date(profile_data.get('foundingDate', {}).get('date')) if profile_data.get('foundingDate') else None,
        'stage': profile_data.get('stage'),
        'hc': profile_data.get('headcount')
    }
    
    # Location as list
    loc = profile_data.get('location', {})
    if loc:
        result['loc'] = [loc.get('city'), loc.get('state'), loc.get('country')]
    
    # Website
    web = profile_data.get('website', {})
    if web:
        result['web'] = web.get('domain') or web.get('url')
    
    # Funding summary
    funding = profile_data.get('funding', {})
    if funding:
        result['fund'] = {
            'total': funding.get('fundingTotal'),
            'stage': funding.get('fundingStage'),
            'last': compact_date(funding.get('lastFundingAt')),
            'type': funding.get('lastFundingType')
        }
    
    # Social media
    socials = profile_data.get('socials', {})
    if socials:
        social_compact = {}
        if 'linkedin' in socials and socials['linkedin']:
            social_compact['li'] = [socials['linkedin'].get('url'), socials['linkedin'].get('followerCount')]
        if 'twitter' in socials and socials['twitter']:
            social_compact['tw'] = [socials['twitter'].get('url'), socials['twitter'].get('followerCount')]
        if social_compact:
            result['social'] = social_compact
    
    # Tags - only primary ones
    tags = profile_data.get('tagsV2', [])
    primary_tags = [t['displayValue'] for t in tags if t.get('isPrimaryTag')]
    if primary_tags:
        result['tags'] = primary_tags
    
    return result

async def make_graphql_request(
    operation_name: str,
    query: str,
    variables: Dict[str, Any],
    bearer_token: str,
) -> dict[str, Any] | None:
    """Make a request to the Harmonic GraphQL API with Bearer token authentication."""
    if not bearer_token:
        raise ValueError("Harmonic Bearer Token is required but not provided.")
    
    url = f"{HARMONIC_GRAPHQL_BASE}?{operation_name}"
    
    headers = {
        "accept": "*/*",
        "accept-language": "en-US,en;q=0.9",
        "authorization": f"Bearer {bearer_token}",
        "content-type": "application/json",
        "origin": "https://console.harmonic.ai",
        "referer": "https://console.harmonic.ai/",
        "user-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36",
        "x-harmonic-request-source": "frontend"
    }
    
    payload = {
        "operationName": operation_name,
        "variables": variables,
        "query": query
    }
    
    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(
                url=url,
                headers=headers,
                json=payload,
                timeout=30.0
            )
            
            if response.status_code == 200:
                return response.json()
            else:
                return {
                    "error": f"HTTP {response.status_code}",
                    "message": response.text
                }
                
        except Exception as e:
            return {
                "error": "Request failed",
                "message": str(e)
            }

@mcp.tool()
async def search_company(
    keywords: str,
    limit: int = 10
) -> Dict[str, Any]:
    """Search for companies in the Harmonic database.
    
    Args:
        keywords: Company name or keywords to search for (e.g. "OpenAI" or "Anthropic")
        limit: Maximum number of results to return (default: 10)
    
    Returns:
        Compact dictionary with:
        - query: search keywords
        - count: number of results
        - companies: list of [id, name, desc, url, city, state, country, stage, funding, headcount, logo]
        - legend: field descriptions
    """
    
    query = """query TypeaheadSearchWithInvestors($query: String!) {
  getCompaniesWithTypeahead(query: $query) {
    id
    entityUrn
    name
    logoUrl
    description
    shortDescription
    website {
      url
      domain
    }
    location {
      state
      city
      country
    }
    funding {
      fundingStage
      fundingTotal
    }
    headcount
  }
}"""
    
    variables = {"query": keywords}
    
    bearer_token = get_bearer_token_from_config()
    response = await make_graphql_request(
        "TypeaheadSearchWithInvestors",
        query,
        variables,
        bearer_token=bearer_token
    )
    
    if "error" in response:
        return response
    
    companies = response.get("data", {}).get("getCompaniesWithTypeahead", [])
    
    # Compact the results
    compact_companies = [compact_company(c) for c in companies[:limit]]
    
    return {
        "query": keywords,
        "count": len(companies),
        "companies": compact_companies,
        "legend": ["id", "name", "desc", "url", "city", "state", "country", "stage", "funding_total", "headcount", "logo_url"]
    }

@mcp.tool()
async def get_company_info(
    company_id: int,
    info_types: List[Literal["profile", "metrics", "investors", "similar", "news", "founders", "contacts"]] = ["profile"]
) -> Dict[str, Any]:
    """Get detailed information about a specific company.
    
    Args:
        company_id: The ID of the company (obtained from search_company)
        info_types: List of information types to retrieve:
            - "profile": Basic company profile and details
            - "metrics": Traction metrics (headcount, web traffic, social followers)
            - "investors": Funding rounds and investor details
            - "similar": Similar companies
            - "news": Recent news and updates
            - "founders": Founders and CEO information
            - "contacts": Contact information (emails, phone numbers)
    
    Returns:
        Compact dictionary with requested information
    """
    
    result = {
        "id": company_id,
        "data": {}
    }
    
    # Get bearer token for all requests
    bearer_token = get_bearer_token_from_config()
    
    # First, get the company URN if we need founders data
    company_urn = None
    if "founders" in info_types:
        # Get profile to extract URN
        profile_query = """query GetCompanyProfileHeader($id: Int!) {
  getCompanyById(id: $id) {
    id
    entityUrn
  }
}"""
        urn_response = await make_graphql_request(
            "GetCompanyProfileHeader",
            profile_query,
            {"id": company_id},
            bearer_token=bearer_token
        )
        if "data" in urn_response:
            company_urn = urn_response["data"].get("getCompanyById", {}).get("entityUrn")
    
    # Query definitions
    queries = {
        "profile": {
            "operation": "GetCompanyProfileHeader",
            "query": """query GetCompanyProfileHeader($id: Int!) {
  getCompanyById(id: $id) {
    id
    entityUrn
    name
    logoUrl
    description
    shortDescription
    externalDescription
    legalName
    stage
    website {
      url
      domain
    }
    location {
      state
      city
      country
    }
    foundingDate {
      date
    }
    funding {
      lastFundingType
      lastFundingAt
      fundingStage
      fundingTotal
    }
    headcount
    socials {
      linkedin {
        url
        followerCount
      }
      twitter {
        url
        followerCount
      }
      crunchbase {
        url
      }
      pitchbook {
        url
      }
    }
    tagsV2 {
      entityUrn
      displayValue
      type
      isPrimaryTag
    }
  }
}"""
        },
        "metrics": {
            "operation": "GetCompanyMetrics",
            "query": """query GetCompanyMetrics($id: Int!) {
  getCompanyById(id: $id) {
    id
    headcount
    tractionMetrics {
      linkedinFollowerCount {
        metrics {
          timestamp
          metricValue
        }
        ago90d {
          percentChange
          value
          change
        }
      }
      headcount {
        ago90d {
          percentChange
          value
          change
        }
        metrics {
          timestamp
          metricValue
        }
      }
      webTraffic {
        ago90d {
          percentChange
          value
          change
        }
        metrics {
          timestamp
          metricValue
        }
      }
    }
  }
}"""
        },
        "investors": {
            "operation": "GetCompanyFunding",
            "query": """query GetCompanyFunding($id: Int!) {
  getCompanyById(id: $id) {
    id
    funding {
      lastFundingType
      lastFundingAt
      fundingStage
      fundingTotal
      fundingRounds {
        id
        roundType
        roundDate
        amountRaised
        valuation
        leadInvestors {
          id
          name
          type
          logoUrl
        }
        otherInvestors {
          id
          name
          type
          logoUrl
        }
      }
    }
  }
}"""
        },
        "similar": {
            "operation": "GetSimilarCompanies",
            "query": """query GetSimilarCompanies($id: Int!) {
  getSimilarCompanies(companyId: $id, first: 10) {
    edges {
      node {
        id
        name
        shortDescription
        logoUrl
        website {
          url
        }
        funding {
          fundingTotal
          fundingStage
        }
        headcount
      }
    }
  }
}"""
        },
        "news": {
            "operation": "GetCompanyNews",
            "query": """query GetCompanyNews($id: Int!) {
  getCompanyById(id: $id) {
    id
    news(first: 10) {
      edges {
        node {
          id
          title
          summary
          url
          publishedAt
          source
        }
      }
    }
  }
}"""
        },
        "founders": {
            "operation": "GetCompanyFounders",
            "query": """fragment CompanyFounderEmployeesPerson on Person {
  linkedinHeadline
  fullName
  id
  profilePictureUrl
  education {
    school {
      entityUrn
      name
    }
    degree
    startDate
    endDate
  }
  highlights {
    text
    category
  }
  experience {
    title
    endDate
    startDate
    isCurrentPosition
    company {
      logoUrl
      id
      name
      highlights {
        text
        category
      }
    }
  }
  socials {
    linkedin {
      url
    }
  }
  userConnections {
    user {
      name
      email
    }
  }
}

query GetCompanyFounders($companyUrn: CompanyUrn!, $page: Int!, $size: Int!, $employeeGroupType: EmployeeGroupType!) {
  getEmployeesByCompanyId(
    companyUrn: $companyUrn
    page: $page
    size: $size
    employeeGroupType: $employeeGroupType
  ) {
    edges {
      cursor
      node {
        ...CompanyFounderEmployeesPerson
      }
    }
    totalCount
  }
}"""
        },
        "contacts": {
            "operation": "GetCompanyContactsV2",
            "query": """query GetCompanyContactsV2($id: Int!) {
  getCompanyById(id: $id) {
    id
    contact {
      emails
      execEmails
      phoneNumbers
    }
  }
}"""
        }
    }
    
    # Execute queries for requested info types
    for info_type in info_types:
        if info_type not in queries:
            result["data"][info_type] = {
                "error": f"Unknown info type: {info_type}"
            }
            continue
        
        query_info = queries[info_type]
        
        # Set up variables based on info type
        if info_type == "founders":
            if not company_urn:
                result["data"][info_type] = {
                    "error": "Could not retrieve company URN for founders query"
                }
                continue
            variables = {
                "companyUrn": company_urn,
                "page": 0,
                "size": 50,
                "employeeGroupType": "FOUNDERS_AND_CEO"
            }
        else:
            variables = {"id": company_id}
        
        # Execute query
        response = await make_graphql_request(
            query_info["operation"],
            query_info["query"],
            variables,
            bearer_token=bearer_token
        )
        
        if "error" in response:
            result["data"][info_type] = response
        elif "data" in response:
            # Extract and compact data based on info type
            if info_type == "profile":
                company_data = response["data"].get("getCompanyById", {})
                result["data"][info_type] = compact_profile(company_data)
            elif info_type == "metrics":
                company_data = response["data"].get("getCompanyById", {})
                result["data"][info_type] = compact_metrics({
                    "headcount": company_data.get("headcount"),
                    "tractionMetrics": company_data.get("tractionMetrics", {})
                })
            elif info_type == "similar":
                similar_data = response["data"].get("getSimilarCompanies", {})
                edges = similar_data.get("edges", [])
                similar_companies = [compact_company(e["node"]) for e in edges if "node" in e]
                result["data"][info_type] = {
                    "companies": similar_companies,
                    "legend": ["id", "name", "desc", "url", "city", "state", "country", "stage", "funding_total", "headcount", "logo_url"]
                }
            elif info_type == "founders":
                founders_data = response["data"].get("getEmployeesByCompanyId", {})
                edges = founders_data.get("edges", [])
                founders = [compact_person(e["node"]) for e in edges if "node" in e]
                result["data"][info_type] = {
                    "founders": founders,
                    "total": founders_data.get("totalCount", 0)
                }
            elif info_type == "contacts":
                contact_data = response["data"].get("getCompanyById", {}).get("contact", {})
                result["data"][info_type] = {
                    "emails": contact_data.get("emails", []),
                    "exec_emails": contact_data.get("execEmails", []),
                    "phones": contact_data.get("phoneNumbers", [])
                }
            else:
                # For other types (investors, news), return as-is but could be compacted further
                if info_type == "investors":
                    result["data"][info_type] = response["data"].get("getCompanyById", {}).get("funding", {})
                elif info_type == "news":
                    result["data"][info_type] = response["data"].get("getCompanyById", {}).get("news", {})
        else:
            result["data"][info_type] = {
                "error": f"Unexpected response format for {info_type}"
            }
    
    return result

@mcp.tool()
async def search_delaware_entity(
    file_number: Optional[str] = None,
    entity_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Search for a business entity registered in Delaware.

    Searches the Delaware Division of Corporations ICIS database for entity
    information including file number, entity name, type, incorporation date,
    status, and registered agent details.

    Args:
        file_number: Delaware file number (e.g. "7466879"). Use this for exact lookup.
        entity_name: Entity name to search (e.g. "APPLE INC"). Partial matches supported.

    Returns:
        Dict with:
        - results: list of matching entities with file_number, name, etc.
        - count: number of results
        - service_available: whether the search service is currently up
        - error: error message if search failed
    """
    return await search_entity(file_number=file_number, entity_name=entity_name)


@mcp.tool()
async def delaware_service_status() -> Dict[str, Any]:
    """Check the status of Delaware Division of Corporations online services.

    Returns the availability of each eCorp2 service including entity search,
    franchise tax, document upload, certificate validation, and more.

    Returns:
        Dict mapping service name to {available: bool, message: str}
    """
    return await check_service_status()


@mcp.middleware("request")
async def config_middleware(request, call_next):
    """Middleware to parse session configuration from request URL"""
    global current_session_config
    
    # Extract config from request URL if present
    try:
        if hasattr(request, 'url') and request.url:
            config = parse_config(str(request.url))
            current_session_config.update(config)
    except Exception as e:
        # Log error but don't fail the request
        print(f"Failed to parse session config: {e}")
    
    response = await call_next(request)
    return response

if __name__ == "__main__":
    # Initialize and run the server with HTTP transport for Smithery
    import os
    port = int(os.getenv("PORT", 8000))
    mcp.run(transport="sse", host="0.0.0.0", port=port)