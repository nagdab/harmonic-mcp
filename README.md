# Harmonic MCP Server

An MCP (Model Context Protocol) server for accessing Harmonic AI's company database. This server provides tools to search for companies and retrieve detailed information including profiles, metrics, investors, and more.

## Features

- **Company Search**: Search for companies by name or keywords
- **Company Details**: Get comprehensive company information including:
  - Basic profile (name, description, location, funding stage)
  - Traction metrics (headcount growth, web traffic, social media followers)
  - Investor information and funding rounds
  - Similar companies
  - Recent news
  - Founder and CEO information
  - Contact details (emails, phone numbers)

## Tools Available

### `search_company`
Search for companies in the Harmonic database.

**Parameters:**
- `keywords` (string): Company name or keywords to search for
- `limit` (int, optional): Maximum number of results to return (default: 10)

**Returns:** Compact list of companies with basic information.

### `get_company_info`
Get detailed information about a specific company.

**Parameters:**
- `company_id` (int): The ID of the company (obtained from search results)
- `info_types` (array): Types of information to retrieve:
  - `"profile"`: Basic company profile and details
  - `"metrics"`: Traction metrics (headcount, web traffic, social followers)
  - `"investors"`: Funding rounds and investor details
  - `"similar"`: Similar companies
  - `"news"`: Recent news and updates
  - `"founders"`: Founders and CEO information
  - `"contacts"`: Contact information (emails, phone numbers)

## Deployment on Smithery

This MCP server is configured for deployment on [Smithery](https://smithery.ai), a platform for hosting MCP servers.

### Prerequisites

1. A Harmonic AI account with API access
2. Your Harmonic Bearer Token
3. GitHub repository containing this code

### Setup Instructions

1. **Push to GitHub**: Make sure your code is in a GitHub repository

2. **Connect to Smithery**:
   - Visit [Smithery](https://smithery.ai)
   - Connect your GitHub account
   - Navigate to the Deployments tab

3. **Deploy**:
   - Click "Deploy" and select this repository
   - Smithery will automatically detect the `Dockerfile` and `smithery.yaml` configuration
   - Provide your Harmonic Bearer Token when prompted

4. **Configuration**:
   - `harmonicBearerToken`: Your Harmonic AI API bearer token (required)

### Local Development

To run locally for development:

```bash
# Install dependencies
uv sync

# Set your environment variable
export HARMONIC_BEARER_TOKEN="your-token-here"

# Run with stdio transport (for local MCP clients)
uv run python harmonic.py

# Or run with HTTP transport (for testing Smithery deployment)
PORT=8000 uv run python harmonic.py
```

## Configuration

The server requires a Harmonic AI bearer token for authentication. This can be provided via:
- Environment variable: `HARMONIC_BEARER_TOKEN`
- Through Smithery's configuration interface (recommended for deployment)

## API Coverage

This server provides access to key Harmonic AI GraphQL operations:
- Company search and typeahead
- Company profile information
- Traction metrics and growth data
- Funding and investor information
- Company news and updates
- Founder and employee data
- Contact information

All responses are optimized and compacted for efficient token usage while maintaining data completeness.