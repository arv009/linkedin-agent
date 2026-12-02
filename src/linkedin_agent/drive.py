"""Google Drive for one person: their own Google sign-in (Connect button on the Connections page).

Used to import data files (CSV, Excel, Google Sheets) into the Data tab, to let the AI read brand docs and
briefs, and to save approved graphics back to Drive.
"""
import io
from pathlib import Path

from . import vault

READABLE = {"application/vnd.google-apps.document": ("text/plain", "doc"),
            "application/vnd.google-apps.spreadsheet": ("text/csv", "csv"),
            "application/vnd.google-apps.presentation": ("text/plain", "slides")}
DATA_MIME = ["text/csv", "application/vnd.ms-excel",
             "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
             "application/vnd.google-apps.spreadsheet"]


class DriveError(Exception):
    pass


def service(uid: int):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    info = vault.load(uid, "google_drive")
    if not info:
        raise DriveError("Google Drive isn't connected. Use Connect on the Connections page.")
    creds = Credentials.from_authorized_user_info(info, info.get("scopes"))
    if not creds.valid:
        try:
            creds.refresh(Request())
        except Exception as e:  # noqa: BLE001
            raise DriveError("Google sign-in expired. Connect Google Drive again.") from e
        vault.save(uid, "google_drive", {**info, "token": creds.token}, account=vault.account(uid, "google_drive"))
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def _run(call):
    try:
        return call.execute()
    except DriveError:
        raise
    except Exception as e:  # noqa: BLE001
        raise DriveError(f"Google Drive error: {str(e)[:200]}") from e


def search(uid: int, query: str = "", data_only: bool = False, limit: int = 25) -> list[dict]:
    q = ["trashed = false"]
    if query:
        safe = query.replace("\\", "\\\\").replace("'", "\\'")
        q.append(f"(name contains '{safe}' or fullText contains '{safe}')")
    if data_only:
        q.append("(" + " or ".join(f"mimeType = '{m}'" for m in DATA_MIME) + ")")
    res = _run(service(uid).files().list(q=" and ".join(q), pageSize=limit, orderBy="modifiedTime desc",
                                         fields="files(id,name,mimeType,modifiedTime,webViewLink)"))
    return res.get("files", [])


def download(uid: int, file_id: str) -> tuple[str, bytes]:
    """(file name, bytes). Google Sheets come back as CSV, Docs and Slides as plain text."""
    svc = service(uid)
    meta = _run(svc.files().get(fileId=file_id, fields="name,mimeType"))
    mime = meta["mimeType"]
    if mime in READABLE:
        export, ext = READABLE[mime]
        data = _run(svc.files().export(fileId=file_id, mimeType=export))
        name = meta["name"] + (".csv" if ext == "csv" else ".txt")
    else:
        data = _run(svc.files().get_media(fileId=file_id))
        name = meta["name"]
    return name, data if isinstance(data, bytes) else str(data).encode()


def read_text(uid: int, file_id: str, max_chars: int = 20000) -> str:
    name, data = download(uid, file_id)
    if name.lower().endswith((".xlsx", ".xls")):
        import pandas as pd
        return pd.read_excel(io.BytesIO(data)).head(200).to_csv(index=False)[:max_chars]
    return data.decode("utf-8", errors="replace")[:max_chars]


def upload(uid: int, path: Path, name: str | None = None) -> str:
    from googleapiclient.http import MediaFileUpload

    mime = "application/pdf" if Path(path).suffix == ".pdf" else "image/png"
    res = _run(service(uid).files().create(body={"name": name or Path(path).name},
                                           media_body=MediaFileUpload(str(path), mimetype=mime),
                                           fields="id,webViewLink"))
    return res.get("webViewLink", "")
