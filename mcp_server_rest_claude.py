#!/usr/bin/python3

# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "fastmcp",
#     "python-dotenv",
#     "httpx"
# ]
# ///

from typing import Any
import httpx
from mcp.server.fastmcp import FastMCP
import sys, os, json
from dotenv import load_dotenv
import uuid
import logging
import time

logging.basicConfig(
    filename=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'app.log'),
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

logging.info('Starting the FastMCP server...')

# Initialize FastMCP server
mcp = FastMCP("CVP MCP Server")

# async function to return creds
async def get_env_vars():
    load_dotenv(dotenv_path=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
    cvp = os.environ.get("CVP")
    cvtoken = os.environ.get("CVPTOKEN")
    if not cvp:
        logging.error("CVP env var is not set — check .env file")
        print("[ERROR] CVP env var is not set", file=sys.stderr)
    if not cvtoken:
        logging.error("CVPTOKEN env var is not set — check .env file")
        print("[ERROR] CVPTOKEN env var is not set", file=sys.stderr)
    datadict = {"cvtoken": cvtoken, "cvp": cvp}
    print(datadict, file=sys.stderr)  # Debug print
    return datadict

# Function to fetch data via GET request from CVP.
async def get_request_cvp(token: str, url: str) -> list[Any] | dict[str, Any]:
    headers = {
        "Accept": "application/json"
    }
    cookies = {
        "access_token": token
    }

    parsed_objects = []
    async with httpx.AsyncClient(verify=False) as client:
        try:
            response = await client.get(url, headers=headers, cookies=cookies, timeout=30.0)
            response.raise_for_status()
            if response.status_code == 204:
                print("Received empty response (204 No Content)", file=sys.stderr)
                return []
            response_text = response.text
        except httpx.HTTPStatusError as exc:
            error = f"HTTP {exc.response.status_code} from {url}: {exc.response.text[:200]}"
            print(f"[ERROR] {error}", file=sys.stderr)
            logging.error(error)
            return {"error": error, "type": "HTTPStatusError"}
        except httpx.RequestError as exc:
            error = f"Request failed for {url}: {exc}"
            print(f"[ERROR] {error}", file=sys.stderr)
            logging.error(error)
            return {"error": error, "type": type(exc).__name__}
        except Exception as exc:
            error = f"Unexpected error for {url}: {exc}"
            print(f"[ERROR] {error}", file=sys.stderr)
            logging.error(error)
            return {"error": error, "type": type(exc).__name__}

    for line in response_text.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            parsed_objects.append(obj)
        except json.JSONDecodeError as e:
            print(f"Failed to parse line:\n{line}\nError: {e}", file=sys.stderr)

    return parsed_objects

# Function to post data to CVP
async def post_request_cvp(token: str, url: str, data: dict[str, Any]) -> dict[str, Any] | None:
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json"
    }
    cookies = {
        "access_token": token
    }

    async with httpx.AsyncClient(verify=False) as client:
        try:
            response = await client.post(url, headers=headers, cookies=cookies, json=data)
            response.raise_for_status()
        except httpx.RequestError as exc:
            print(f"Request failed: {exc}", file=sys.stderr)
            return None

    return response.json()

# Get inventory tool returns inventory
@mcp.tool()
async def get_inventory() -> str:
    """Gets the inventory of devices from CVP"""
    cvdata = await get_env_vars()
    print(cvdata, file=sys.stderr)
    cvtoken = cvdata["cvtoken"]
    cvp = cvdata["cvp"]
    devices = await get_request_cvp(cvtoken, f"https://{cvp}/api/resources/inventory/v1/Device/all")
    try:
        return json.dumps(devices, indent=2)
    except TypeError as e:
        error_message = f"Had an issue converting response to JSON: {str(e)}"
        print(f"[ERROR] {error_message}", file=sys.stderr)
        return json.dumps({"error": error_message})

# Get events returns all the events from CVP, optionally filtered by device IDs
@mcp.tool()
async def get_events(device_ids: list[str] | None = None) -> str:
    """Gets events from CVP. Optionally filter by a list of device IDs (e.g. ['SN-dc1-leaf1a', 'SN-dc1-spine1'])
    to avoid fetching the full unfiltered dataset which can be very large."""
    cvdata = await get_env_vars()
    cvtoken = cvdata["cvtoken"]
    cvp = cvdata["cvp"]
    events = await get_request_cvp(cvtoken, f"https://{cvp}/api/resources/event/v1/Event/all")
    try:
        if device_ids:
            # Normalize: strip 'SN-' prefix if caller passed raw hostnames
            normalized = [d[3:] if d.startswith("SN-") else d for d in device_ids]
            filtered = []
            for event in events:
                components = event.get("result", {}).get("value", {}).get("components", {}).get("components", [])
                device_component = next(
                    (c for c in components if c.get("type") == "COMPONENT_TYPE_DEVICE"),
                    None
                )
                if device_component:
                    dev_id = device_component.get("uniqueId", "")
                    # uniqueId may be 'SN-<hostname>' or just '<hostname>'
                    dev_name = dev_id[3:] if dev_id.startswith("SN-") else dev_id
                    if dev_name in normalized:
                        filtered.append(event)
            logging.info(f"get_events: filtered {len(events)} events down to {len(filtered)} for devices {device_ids}")
            return json.dumps(filtered, indent=2)
        return json.dumps(events, indent=2)
    except TypeError as e:
        error_message = f"Had an issue converting response to JSON: {str(e)}"
        print(f"[ERROR] {error_message}", file=sys.stderr)
        return json.dumps({"error": error_message})

# Get connectivity monitor returns jitter, latency, packet loss and http response time
@mcp.tool()
async def get_connectivity_monitor() -> str:
    """Gets All of the Connectivity Monitor data from CVP"""
    cvdata = await get_env_vars()
    cvtoken = cvdata["cvtoken"]
    cvp = cvdata["cvp"]
    events = await get_request_cvp(cvtoken, f"https://{cvp}/api/resources/connectivitymonitor/v1/ProbeStats/all")
    try:
        return json.dumps(events, indent=2)
    except TypeError as e:
        error_message = f"Had an issue converting response to JSON: {str(e)}"
        print(f"[ERROR] {error_message}", file=sys.stderr)
        return json.dumps({"error": error_message})

# Create a tag
@mcp.tool()
async def create_tag(tag_name: str, tag_value: str) -> str:
    """Creates a tag in CVP"""
    cvdata = await get_env_vars()
    cvtoken = cvdata["cvtoken"]
    cvp = cvdata["cvp"]
    url = f"https://{cvp}/api/resources/tag/v2/TagConfig"

    ws = f"https://{cvp}/api/resources/workspace/v1/WorkspaceConfig"
    workspace_name = str(uuid.uuid4())
    ws_data = {
        "key": {
            "workspaceId": workspace_name
        },
        "displayName": workspace_name[0:8] + "API demo",
        "description": "API demo"
    }
    ws_build = {
        "key": {
            "workspaceId": workspace_name
        },
        "displayName": workspace_name[0:8] + "API demo",
        "description": "API demo",
        "request": "REQUEST_START_BUILD",
        "requestParams": {
            "requestId": str(uuid.uuid4())
        }
    }
    ws_submit = {
        "key": {
            "workspaceId": workspace_name
        },
        "displayName": workspace_name[0:8] + "API demo",
        "description": "API demo",
        "request": "REQUEST_SUBMIT",
        "requestParams": {
            "requestId": str(uuid.uuid4())
        }
    }
    data = {
        "key": {
            "workspace_id": workspace_name,
            "element_type": "ELEMENT_TYPE_DEVICE",
            "label": tag_name,
            "value": tag_value
        }
    }

    try:
        create_ws = await post_request_cvp(cvtoken, ws, ws_data)
        print(f"Workspace created: {create_ws}", file=sys.stderr)
        response = await post_request_cvp(cvtoken, url, data)
        build_ws = await post_request_cvp(cvtoken, ws, ws_build)
        print(f"Workspace build: {build_ws}", file=sys.stderr)
        logging.info(f"Workspace build: {build_ws}")
        time.sleep(10)
        submit_ws = await post_request_cvp(cvtoken, ws, ws_submit)
        print(f"Workspace submitted: {submit_ws}", file=sys.stderr)
        logging.info(f"Workspace submitted: {submit_ws}")
        return json.dumps(submit_ws, indent=2)
    except TypeError as e:
        error_message = f"Had an issue converting response to JSON: {str(e)}"
        print(f"[ERROR] {error_message}", file=sys.stderr)
        return json.dumps({"error": error_message})
if __name__ == '__main__':
    mcp.run()