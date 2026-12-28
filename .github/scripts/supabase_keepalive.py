"""Check Supabase project health, auto-resume if paused, and generate activity.

Supabase Free projects pause after 7 days without activity. A regular
authenticated API call resets that inactivity timer; if the project is already
paused (INACTIVE), the Management API can restore it automatically when a
personal access token with `project_admin_write` is available.

Environment variables:
    SUPABASE_REF           Project reference (default: pjrktfcdnzupdmrzuhvh)
    SUPABASE_ANON_KEY      Public anon key used for the keep-alive ping
    SUPABASE_ACCESS_TOKEN  Optional Management API PAT used to check/resume
    SUPABASE_TIMEOUT       Per-request timeout in seconds (default: 20)
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

REF = os.getenv("SUPABASE_REF", "pjrktfcdnzupdmrzuhvh").strip()
ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "").strip()
ACCESS_TOKEN = os.getenv("SUPABASE_ACCESS_TOKEN", "").strip()
MANAGEMENT_URL = os.getenv("SUPABASE_MANAGEMENT_URL", "https://api.supabase.com/v1").rstrip("/")
TIMEOUT = float(os.getenv("SUPABASE_TIMEOUT", "20"))


def _request(url: str, *, method: str = "GET", headers: dict[str, str] | None = None,
             body: bytes | None = None) -> tuple[int, str]:
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except urllib.error.URLError as exc:
        return 0, str(exc.reason)


def project_status(token: str, ref: str) -> str | None:
    """Return the project status from the Management API, or None on error."""
    if not token:
        return None
    code, text = _request(
        f"{MANAGEMENT_URL}/projects/{ref}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    if code == 200:
        try:
            status = json.loads(text).get("status")
            return str(status) if status else None
        except json.JSONDecodeError:
            return None
    print(f"[SUPABASE] status check failed: HTTP {code} {text[:200]}")
    return None


def restore_project(token: str, ref: str) -> bool:
    """Call POST /v1/projects/{ref}/restore to resume a paused project."""
    code, text = _request(
        f"{MANAGEMENT_URL}/projects/{ref}/restore",
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        body=b"{}",
    )
    if code in (200, 201, 202):
        print("[SUPABASE] restore requested successfully")
        return True
    print(f"[SUPABASE] restore failed: HTTP {code} {text[:300]}")
    return False


def ping_project(ref: str, anon_key: str) -> int:
    """Generate authenticated project activity via GoTrue + PostgREST."""
    headers = {"apikey": anon_key} if anon_key else {}
    if anon_key:
        headers["Authorization"] = f"Bearer {anon_key}"

    # GoTrue health returns 200 with a valid anon key and reaches the project's
    # API gateway + Auth service, so it both checks availability and counts as
    # activity against the 7-day Free-plan pause timer.
    code, text = _request(f"https://{ref}.supabase.co/auth/v1/health", headers=headers)
    print(f"[SUPABASE] ping /auth/v1/health -> HTTP {code} {text[:120]}")

    # Also touch PostgREST with the same key to generate DB-side activity.
    rest_code, rest_text = _request(f"https://{ref}.supabase.co/rest/v1/", headers=headers)
    print(f"[SUPABASE] ping /rest/v1/ -> HTTP {rest_code} {rest_text[:120]}")
    return code


def wait_until_active(token: str, ref: str, timeout: int = 420, interval: int = 15) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = project_status(token, ref)
        print(f"[SUPABASE] project status: {status}")
        if status == "ACTIVE":
            return True
        if status and status not in ("INACTIVE", "RESTORING", "RESTORE_FAILED"):
            return False
        time.sleep(interval)
    return False


def main() -> int:
    if not REF:
        print("[SUPABASE] SUPABASE_REF is empty")
        return 1

    if ACCESS_TOKEN:
        status = project_status(ACCESS_TOKEN, REF)
        if status == "INACTIVE":
            print("[SUPABASE] project is paused — requesting restore")
            if not restore_project(ACCESS_TOKEN, REF):
                return 1
            if not wait_until_active(ACCESS_TOKEN, REF):
                print("[SUPABASE] project did not become ACTIVE in time")
                return 1
        elif status == "RESTORING":
            print("[SUPABASE] project is already restoring — waiting")
            if not wait_until_active(ACCESS_TOKEN, REF):
                return 1
        elif status is None:
            print("[SUPABASE] could not read Management API status; continuing with ping")
    else:
        print("[SUPABASE] SUPABASE_ACCESS_TOKEN not set: skipping status/restore. "
              "Add a PAT secret with project_admin_write to enable auto-resume.")

    code = ping_project(REF, ANON_KEY)
    # 2xx/3xx/4xx all prove the API gateway is up; 5xx or network failure means down.
    if code == 0 or code >= 500:
        print("[SUPABASE] project appears unavailable")
        return 1
    print("[SUPABASE] keep-alive OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
