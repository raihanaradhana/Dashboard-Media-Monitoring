import contextlib
from datetime import datetime
import io
import math
import re
from urllib.parse import urlparse
import uuid
import pandas as pd
import plotly.graph_objects as go
import requests
from requests.adapters import HTTPAdapter
import streamlit as st
from urllib3.util.retry import Retry

# ==============================================================================
# KONFIGURASI HALAMAN (WIDE LAYOUT)
# ==============================================================================
st.set_page_config(
    page_title="Telkomsel · Media Monitoring Area 4",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ==============================================================================
# KONSTANTA WARNA, KATEGORI & FORMATTER INDONESIA
# ==============================================================================
OPERATOR_ORDER = ["Telkomsel", "XLSmart", "Indosat", "Lainnya"]
REGION_CAT_ORDER = ["Corporate Image", "Network", "Sales", "Others"]
REGION_TABLE_COLS = [1.10, 0.58, 2.98, 1.05, 0.78, 0.68, 0.70]

OPERATOR_COLORS = {
    "telkomsel": "#DC2626",  # Merah Telkomsel
    "xlsmart": "#1E3A8A",    # Biru Tua XLSmart
    "xl": "#1E3A8A",
    "indosat": "#EAB308",    # Kuning Indosat
    "lainnya": "#94A3B8",    # Abu-abu Slate
}

# (Background pudar, Teks kontras) untuk tabel & highlight
OPERATOR_PILL_STYLES = {
    "Telkomsel": ("#FFE4E6", "#BE123C"),  # Merah pudar
    "XLSmart": ("#DBEAFE", "#1E3A8A"),    # Biru tua pudar
    "Indosat": ("#FEF9C3", "#854D0E"),    # Kuning pudar
    "Lainnya": ("#F1F5F9", "#475569"),    # Abu-abu pudar
}

# (Background, Border, Label Title, Value Text) untuk kotak OPERATOR TERBANYAK
OPERATOR_HIGHLIGHT_STYLES = {
    "Telkomsel": ("#FFF1F2", "#FFE4E6", "#9F1239", "#BE123C"),
    "XLSmart": ("#EFF6FF", "#DBEAFE", "#1E40AF", "#1E3A8A"),
    "Indosat": ("#FEFCE8", "#FEF08A", "#A16207", "#854D0E"),
    "Lainnya": ("#F8FAFC", "#E2E8F0", "#475569", "#334155"),
}

BULAN_ID = [
    "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
    "Jul", "Agu", "Sep", "Okt", "Nov", "Des",
]

_CSV_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/csv,text/plain;q=0.9,*/*;q=0.8",
    "Accept-Encoding": "gzip, deflate",
}


def _safe_cell_str(val, default=""):
  if pd.isna(val):
    return default
  s = str(val).strip()
  return s if s else default


def _build_csv_session(max_retries=2):
  retry = Retry(
      total=max_retries,
      connect=max_retries,
      read=max_retries,
      status=max_retries,
      backoff_factor=0.6,
      status_forcelist=(429, 500, 502, 503, 504),
      allowed_methods=("GET",),
      raise_on_status=False,
  )
  adapter = HTTPAdapter(max_retries=retry)
  session = requests.Session()
  session.mount("https://", adapter)
  session.mount("http://", adapter)
  return session


def _read_csv_with_timeout(url, timeout=(5, 20), max_retries=2):
  clean_url = str(url or "").strip()
  if not clean_url:
    raise ValueError("URL CSV kosong.")

  with _build_csv_session(max_retries=max_retries) as session:
    resp = session.get(
        clean_url,
        headers=_CSV_HEADERS,
        timeout=timeout,
        allow_redirects=True,
    )

  if resp.status_code != 200:
    raise RuntimeError(
        f"HTTP {resp.status_code} saat memuat CSV\n"
        f"URL awal: {clean_url}\n"
        f"URL akhir: {resp.url}\n"
        f"Cuplikan respons: {resp.text[:250]}"
    )

  raw = resp.content
  if not raw or not raw.strip():
    raise ValueError("Respons CSV dari Google Sheets kosong.")

  head = raw.lstrip(b"\xef\xbb\xbf \r\n\t")[:64].lower()
  if head.startswith((b"<!doctype", b"<html")):
    raise ValueError(
        "Respons dari Google Sheets berupa halaman HTML, bukan CSV. "
        "Periksa status Publish to web atau parameter gid."
    )

  try:
    return pd.read_csv(io.BytesIO(raw), low_memory=False)
  except UnicodeDecodeError:
    return pd.read_csv(io.BytesIO(raw), encoding="latin-1", low_memory=False)


def _empty_news_df():
  return pd.DataFrame({
      "judul berita": pd.Series(dtype="object"),
      "operator": pd.Series(dtype="object"),
      "link berita": pd.Series(dtype="object"),
      "tanggal": pd.Series(dtype="datetime64[ns]"),
      "wilayah": pd.Series(dtype="object"),
      "kategori berita": pd.Series(dtype="object"),
      "sentiment": pd.Series(dtype="object"),
  })


def get_donut_line_color(op_name, fallback_hex):
  """Menaikkan sedikit kecerahan garis tipis agar kontras di latar hijau gelap."""
  dark_bg_line_map = {
      "Telkomsel": "#EF4444",
      "XLSmart": "#3B82F6",
      "Indosat": "#EAB308",
      "Lainnya": "#94A3B8",
  }
  return dark_bg_line_map.get(op_name, fallback_hex)


def fmt_int(val):
  try:
    return f"{int(val):,}".replace(",", ".")
  except Exception:
    return "0"


def fmt_pct(part, total):
  if not total or total <= 0 or part <= 0:
    return "0%"
  pct = (part / total) * 100
  if pct == 100:
    return "100%"
  if pct < 10 and round(pct, 2) != round(pct, 1):
    return f"{pct:.2f}%".replace(".", ",")
  return f"{pct:.1f}%".replace(".", ",")


def fmt_indo_date(dt):
  if pd.isna(dt):
    return "-"
  try:
    d = pd.to_datetime(dt)
    return f"{d.day:02d} {BULAN_ID[d.month - 1]} {d.year}"
  except Exception:
    return str(dt)


def normalize_operator(val):
  s = str(val).strip().lower()
  if "telkomsel" in s or "tsel" in s:
    return "Telkomsel"
  if "xl" in s or "smartfren" in s or "axis" in s:
    return "XLSmart"
  if "indosat" in s or "im3" in s or "tri" in s or "ioh" in s:
    return "Indosat"
  return "Lainnya"


def normalize_wilayah(val):
  s = str(val).strip().lower()
  if "sulawesi" in s:
    return "Sulawesi"
  if "kalimantan" in s:
    return "Kalimantan"
  if "puma" in s or "papua" in s or "maluku" in s:
    return "Puma"
  return str(val).strip().capitalize()


def normalize_kategori(val):
  s = str(val).strip().lower()
  if "corporate" in s:
    return "Corporate Image"
  if "sales" in s:
    return "Sales"
  if "network" in s:
    return "Network"
  return "Others"


def extract_domain(url):
  u = str(url or "").strip()
  if not u:
    return "-"
  try:
    parsed = urlparse(u if u.startswith("http") else "https://" + u)
    host = parsed.netloc or u.split("/")[0]
    return re.sub(r"^www\.", "", host, flags=re.IGNORECASE)
  except Exception:
    return u


def escape_html(text):
  return (
      str(text or "")
      .replace("&", "&amp;")
      .replace("<", "&lt;")
      .replace(">", "&gt;")
      .replace('"', "&quot;")
  )


def render_bullets_html(bullets_list):
  if not bullets_list:
    return (
        '<p style="font-size:12.5px;color:#6B7280;margin:0;">Belum ada rincian'
        ' poin.</p>'
    )
  items_html = []
  for item in bullets_list:
    # Hapus hanya penanda list tunggal (*, -, •, 1.) tanpa memotong tanda bold (**)
    clean_item = re.sub(r"^(?:[\-\•]|\*(?!\*)|\d+\.)+\s*", "", str(item).strip()).strip()
    safe_item = escape_html(clean_item)
    has_bold = False
    if "**" in safe_item:
      new_item = re.sub(
          r"\*\*(.+?)\*\*",
          r'<b style="color:#111827;font-weight:600;">\1</b>',
          safe_item,
      )
      has_bold = new_item != safe_item
      safe_item = new_item.replace("**", "")
    if not has_bold and ":" in safe_item and safe_item.index(":") <= 55:
      label_part, body_part = safe_item.split(":", 1)
      safe_item = (
          f'<b style="color:#111827;font-weight:600;">{label_part}:</b>{body_part}'
      )
    items_html.append(f"<li>{safe_item}</li>")
  return f'<ul class="an-bullet-list">{"".join(items_html)}</ul>'


def get_sorted_donut_data(series_op):
  counts = series_op.value_counts()
  items = []
  for op in OPERATOR_ORDER:
    c = int(counts.get(op, 0))
    if c > 0:
      items.append((op, c))
  if not items:
    items = [(op, 0) for op in OPERATOR_ORDER]
  else:
    items.sort(key=lambda x: x[1], reverse=True)
  labels = [x[0] for x in items]
  values = [x[1] for x in items]
  colors = [OPERATOR_COLORS.get(lbl.lower(), "#94A3B8") for lbl in labels]
  return labels, values, colors


def convert_df_to_excel(df):
  output = io.BytesIO()
  with pd.ExcelWriter(output, engine="openpyxl") as writer:
    df.to_excel(writer, index=False, sheet_name="Daftar Berita")
  return output.getvalue()


def build_rounded_segment_path(x0, x1, y0, y1, round_left=False, round_right=False):
  """Membangun path SVG pill/rounded untuk segmen bar bertumpuk agar ujung luar membulat."""
  rx = min(2.2, max(0.0, (x1 - x0) / 2.0))
  ry = min(0.28, (y1 - y0) / 2.0)

  start = f"M {x0 + rx:.3f},{y1:.3f}" if round_left else f"M {x0:.3f},{y1:.3f}"
  top_right = (
      f"L {x1 - rx:.3f},{y1:.3f} Q {x1:.3f},{y1:.3f} {x1:.3f},{y1 - ry:.3f}"
      if round_right
      else f"L {x1:.3f},{y1:.3f}"
  )
  bottom_right = (
      f"L {x1:.3f},{y0 + ry:.3f} Q {x1:.3f},{y0:.3f} {x1 - rx:.3f},{y0:.3f}"
      if round_right
      else f"L {x1:.3f},{y0:.3f}"
  )
  bottom_left = (
      f"L {x0 + rx:.3f},{y0:.3f} Q {x0:.3f},{y0:.3f} {x0:.3f},{y0 + ry:.3f} "
      f"L {x0:.3f},{y1 - ry:.3f} Q {x0:.3f},{y1:.3f} {x0 + rx:.3f},{y1:.3f} Z"
      if round_left
      else f"L {x0:.3f},{y0:.3f} Z"
  )
  return f"{start} {top_right} {bottom_right} {bottom_left}"


# ==============================================================================
# INISIALISASI SESSION STATE & PROSES PENDING SLICE CLICK (SEBELUM WIDGET DIBUAT)
# ==============================================================================
DEFAULT_START = pd.to_datetime("2026-12-01")
DEFAULT_END = pd.to_datetime("2026-12-31")

if "filter_wilayah" not in st.session_state or st.session_state.filter_wilayah == "Area":
  st.session_state.filter_wilayah = "Area 4"
if "filter_periode" not in st.session_state:
  st.session_state.filter_periode = [DEFAULT_START, DEFAULT_END]
if "op_telkomsel" not in st.session_state:
  st.session_state.op_telkomsel = True
if "op_xlsmart" not in st.session_state:
  st.session_state.op_xlsmart = True
if "op_indosat" not in st.session_state:
  st.session_state.op_indosat = True
if "op_lainnya" not in st.session_state:
  st.session_state.op_lainnya = True
if "history_state" not in st.session_state:
  st.session_state.history_state = []
if "slice_active" not in st.session_state:
  st.session_state.slice_active = False
if "slice_op" not in st.session_state:
  st.session_state.slice_op = None
if "slice_region" not in st.session_state:
  st.session_state.slice_region = None
if "chart_nonce" not in st.session_state:
  st.session_state.chart_nonce = 0
if "pending_slice_action" not in st.session_state:
  st.session_state.pending_slice_action = None

# Eksekusi pembaruan filter dari klik slice sebelum widget navbar diinstansiasi
if st.session_state.pending_slice_action is not None:
  action = st.session_state.pending_slice_action
  st.session_state.pending_slice_action = None
  clicked_op = action["op"]
  region_name = action["region"]

  is_same_slice = (
      st.session_state.slice_active
      and st.session_state.slice_op == clicked_op
      and st.session_state.slice_region == region_name
  )

  if is_same_slice:
    st.session_state.filter_wilayah = "Area 4"
    st.session_state.op_telkomsel = True
    st.session_state.op_xlsmart = True
    st.session_state.op_indosat = True
    st.session_state.op_lainnya = True
    st.session_state.slice_active = False
    st.session_state.slice_op = None
    st.session_state.slice_region = None
  else:
    st.session_state.filter_wilayah = region_name
    st.session_state.op_telkomsel = clicked_op == "Telkomsel"
    st.session_state.op_xlsmart = clicked_op == "XLSmart"
    st.session_state.op_indosat = clicked_op == "Indosat"
    st.session_state.op_lainnya = clicked_op == "Lainnya"
    st.session_state.slice_active = True
    st.session_state.slice_op = clicked_op
    st.session_state.slice_region = region_name

  st.session_state.chart_nonce += 1


def queue_slice_selection(clicked_op, region_name="Area 4"):
  st.session_state.pending_slice_action = {
      "op": clicked_op,
      "region": region_name,
  }
  st.rerun()


def on_navbar_filter_change():
  st.session_state.slice_active = False
  st.session_state.slice_op = None
  st.session_state.slice_region = None
  st.session_state.chart_nonce += 1


def save_current_state():
  snap = {
      "wilayah": st.session_state.filter_wilayah,
      "periode": tuple(st.session_state.filter_periode)
      if isinstance(st.session_state.filter_periode, (list, tuple))
      else (st.session_state.filter_periode,),
      "tsel": st.session_state.op_telkomsel,
      "xl": st.session_state.op_xlsmart,
      "isat": st.session_state.op_indosat,
      "lainnya": st.session_state.op_lainnya,
      "slice_active": st.session_state.slice_active,
      "slice_op": st.session_state.slice_op,
      "slice_region": st.session_state.slice_region,
  }
  if not st.session_state.history_state or st.session_state.history_state[-1] != snap:
    st.session_state.history_state.append(snap)


def go_back():
  if len(st.session_state.history_state) > 1:
    st.session_state.history_state.pop()
    prev = st.session_state.history_state[-1]
    w_val = prev["wilayah"]
    st.session_state.filter_wilayah = "Area 4" if w_val == "Area" else w_val
    st.session_state.filter_periode = list(prev["periode"])
    st.session_state.op_telkomsel = prev["tsel"]
    st.session_state.op_xlsmart = prev["xl"]
    st.session_state.op_indosat = prev["isat"]
    st.session_state.op_lainnya = prev["lainnya"]
    st.session_state.slice_active = prev.get("slice_active", False)
    st.session_state.slice_op = prev.get("slice_op", None)
    st.session_state.slice_region = prev.get("slice_region", None)
    st.session_state.chart_nonce += 1


def reset_filters():
  st.session_state.filter_wilayah = "Area 4"
  st.session_state.filter_periode = [DEFAULT_START, DEFAULT_END]
  st.session_state.op_telkomsel = True
  st.session_state.op_xlsmart = True
  st.session_state.op_indosat = True
  st.session_state.op_lainnya = True
  st.session_state.slice_active = False
  st.session_state.slice_op = None
  st.session_state.slice_region = None
  st.session_state.chart_nonce += 1
  st.session_state.history_state.clear()


# ==============================================================================
# FULL-WIDTH STICKY NAVBAR CONTAINER
# ==============================================================================
@contextlib.contextmanager
def fixed_navbar_container(y=0, y_unit="px", background_color="#FFFFFF"):
  unique_id = str(uuid.uuid4()).replace("-", "")[:8]
  container_key = f"fixed_nav_{unique_id}"
  y_val = f"{y}{y_unit}" if isinstance(y, (int, float)) else y

  st.markdown(
      f"""
<style>
div.st-key-{container_key} {{
    position: fixed !important;
    top: {y_val} !important;
    left: 50% !important;
    right: 50% !important;
    margin-left: -50vw !important;
    margin-right: -50vw !important;
    width: 100vw !important;
    z-index: 999999 !important;
    background-color: {background_color} !important;
    padding: 10px max(calc((100vw - 1360px) / 2 + 28px), 28px) 12px max(calc((100vw - 1360px) / 2 + 28px), 28px) !important;
    border-radius: 0px !important;
    border: none !important;
    border-bottom: 1px solid #E5E7EB !important;
    box-shadow: 0 1px 4px rgba(17, 24, 39, 0.03) !important;
    box-sizing: border-box !important;
}}

@media (max-width: 900px) {{
    div.st-key-{container_key} {{
        position: relative !important;
        top: auto !important;
        left: auto !important;
        right: auto !important;
        margin-left: 0 !important;
        margin-right: 0 !important;
        width: 100% !important;
        padding: 12px !important;
        border-radius: 12px !important;
        border: 1px solid #E5E7EB !important;
        box-sizing: border-box !important;
    }}
}}
</style>
""",
      unsafe_allow_html=True,
  )

  with st.container(key=container_key):
    yield


# ==============================================================================
# GLOBAL CSS STYLING
# ==============================================================================
st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

header[data-testid="stHeader"], #MainMenu, footer, [data-testid="stToolbar"] {
    display: none !important;
}

.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"], .main {
    background-color: #F4F5F3 !important;
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
    color: #111827 !important;
}

.main .block-container, [data-testid="stMainBlockContainer"] {
    max-width: 1360px !important;
    padding-top: 0.5rem !important;
    padding-bottom: 2.5rem !important;
    padding-left: 28px !important;
    padding-right: 28px !important;
    margin: 0 auto !important;
    overflow: visible !important;
}

/* Spacer kompensasi tinggi sticky navbar 1-baris filter */
.navbar-spacer {
    margin-top: 120px;
}
@media (max-width: 900px) {
    .navbar-spacer {
        margin-top: 14px !important;
    }
    .main .block-container, [data-testid="stMainBlockContainer"] {
        padding-left: 14px !important;
        padding-right: 14px !important;
    }
}

/* ==========================================================================
   REGION SEGMENTED CONTROL: 1 BARIS (Area 4 | Sulawesi | Kalimantan | Puma)
   ========================================================================== */
div.st-key-wilayah_wrap div[data-testid="stRadio"] > div[role="radiogroup"] {
    display: inline-flex !important;
    flex-direction: row !important;
    flex-wrap: nowrap !important;
    align-items: center !important;
    gap: 2px !important;
    background-color: #EDF0EE !important;
    border: 1px solid #E2E6E3 !important;
    border-radius: 10px !important;
    padding: 3px !important;
    height: 36px !important;
    box-sizing: border-box !important;
}
div.st-key-wilayah_wrap div[data-testid="stRadio"] > div[role="radiogroup"] label {
    background-color: transparent !important;
    border: none !important;
    border-radius: 7px !important;
    padding: 0 12px !important;
    height: 28px !important;
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    margin: 0 !important;
    cursor: pointer !important;
    white-space: nowrap !important;
    transition: all 0.15s ease !important;
}
div.st-key-wilayah_wrap div[data-testid="stRadio"] > div[role="radiogroup"] label > div:first-child,
div.st-key-wilayah_wrap div[data-testid="stRadio"] > div[role="radiogroup"] label > span:first-of-type {
    display: none !important;
    width: 0 !important;
    height: 0 !important;
    margin: 0 !important;
    padding: 0 !important;
}
div.st-key-wilayah_wrap div[data-testid="stRadio"] > div[role="radiogroup"] label p,
div.st-key-wilayah_wrap div[data-testid="stRadio"] > div[role="radiogroup"] label span {
    font-size: 12px !important;
    font-weight: 500 !important;
    color: #4B5563 !important;
    margin: 0 !important;
    line-height: 1 !important;
}
div.st-key-wilayah_wrap div[data-testid="stRadio"] > div[role="radiogroup"] label[data-checked="true"],
div.st-key-wilayah_wrap div[data-testid="stRadio"] > div[role="radiogroup"] label:has(input:checked) {
    background-color: #183126 !important;
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.12) !important;
}
div.st-key-wilayah_wrap div[data-testid="stRadio"] > div[role="radiogroup"] label[data-checked="true"] p,
div.st-key-wilayah_wrap div[data-testid="stRadio"] > div[role="radiogroup"] label:has(input:checked) p,
div.st-key-wilayah_wrap div[data-testid="stRadio"] > div[role="radiogroup"] label[data-checked="true"] span,
div.st-key-wilayah_wrap div[data-testid="stRadio"] > div[role="radiogroup"] label:has(input:checked) span {
    color: #FFFFFF !important;
    font-weight: 600 !important;
}

/* ==========================================================================
   DATE INPUT COMPACT (TINGGI 36PX SEJAJAR DENGAN KONTROL LAIN)
   ========================================================================== */
div[data-testid="stDateInput"] {
    width: 100% !important;
}
div[data-testid="stDateInput"] > div[data-baseweb="input"],
div[data-testid="stDateInput"] > div > div {
    background-color: #FFFFFF !important;
    border: 1px solid #E2E6E3 !important;
    border-radius: 8px !important;
    min-height: 36px !important;
    height: 36px !important;
    box-sizing: border-box !important;
    box-shadow: none !important;
}
div[data-testid="stDateInput"] input {
    font-size: 12px !important;
    font-weight: 500 !important;
    color: #111827 !important;
    background-color: transparent !important;
    border: none !important;
    padding: 0 10px !important;
    height: 34px !important;
    line-height: 34px !important;
}

/* ==========================================================================
   OPERATOR CHECKBOXES DENGAN WARNA KOTAK MASING-MASING OPERATOR
   ========================================================================== */
div[data-testid="stCheckbox"] {
    margin: 0 !important;
}
div[data-testid="stCheckbox"] label {
    background-color: #FFFFFF !important;
    border: 1px solid #E2E6E3 !important;
    border-radius: 8px !important;
    padding: 0 10px !important;
    height: 36px !important;
    min-height: 36px !important;
    display: inline-flex !important;
    align-items: center !important;
    width: 100% !important;
    box-sizing: border-box !important;
    margin: 0 !important;
    white-space: nowrap !important;
}
div[data-testid="stCheckbox"] label p {
    font-size: 12px !important;
    font-weight: 500 !important;
    color: #1F2937 !important;
    margin: 0 !important;
    white-space: nowrap !important;
}
div.st-key-chk_wrap_tsel label[data-baseweb="checkbox"] > span:first-of-type,
div.st-key-chk_wrap_tsel label[data-baseweb="checkbox"] > div:first-child {
    border-color: #DC2626 !important;
    border-radius: 4px !important;
}
div.st-key-chk_wrap_tsel label[data-baseweb="checkbox"]:has(input:checked) > span:first-of-type,
div.st-key-chk_wrap_tsel label[data-baseweb="checkbox"]:has(input:checked) > div:first-child {
    background-color: #DC2626 !important;
    border-color: #DC2626 !important;
}

div.st-key-chk_wrap_xl label[data-baseweb="checkbox"] > span:first-of-type,
div.st-key-chk_wrap_xl label[data-baseweb="checkbox"] > div:first-child {
    border-color: #1E3A8A !important;
    border-radius: 4px !important;
}
div.st-key-chk_wrap_xl label[data-baseweb="checkbox"]:has(input:checked) > span:first-of-type,
div.st-key-chk_wrap_xl label[data-baseweb="checkbox"]:has(input:checked) > div:first-child {
    background-color: #1E3A8A !important;
    border-color: #1E3A8A !important;
}

div.st-key-chk_wrap_isat label[data-baseweb="checkbox"] > span:first-of-type,
div.st-key-chk_wrap_isat label[data-baseweb="checkbox"] > div:first-child {
    border-color: #EAB308 !important;
    border-radius: 4px !important;
}
div.st-key-chk_wrap_isat label[data-baseweb="checkbox"]:has(input:checked) > span:first-of-type,
div.st-key-chk_wrap_isat label[data-baseweb="checkbox"]:has(input:checked) > div:first-child {
    background-color: #EAB308 !important;
    border-color: #EAB308 !important;
}

div.st-key-chk_wrap_other label[data-baseweb="checkbox"] > span:first-of-type,
div.st-key-chk_wrap_other label[data-baseweb="checkbox"] > div:first-child {
    border-color: #64748B !important;
    border-radius: 4px !important;
}
div.st-key-chk_wrap_other label[data-baseweb="checkbox"]:has(input:checked) > span:first-of-type,
div.st-key-chk_wrap_other label[data-baseweb="checkbox"]:has(input:checked) > div:first-child {
    background-color: #64748B !important;
    border-color: #64748B !important;
}

/* ==========================================================================
   TOMBOL URUNGKAN & RESET
   ========================================================================== */
div.st-key-btn_back button,
div.st-key-btn_reset button {
    background-color: #FFFFFF !important;
    border: 1px solid #E2E6E3 !important;
    color: #374151 !important;
    border-radius: 8px !important;
    font-size: 12px !important;
    font-weight: 500 !important;
    padding: 0 12px !important;
    height: 36px !important;
    min-height: 36px !important;
    white-space: nowrap !important;
    box-shadow: none !important;
}
div.st-key-btn_back button:hover,
div.st-key-btn_reset button:hover {
    background-color: #F9FAFB !important;
    border-color: #D1D5DB !important;
    color: #111827 !important;
}
div.st-key-btn_reset button p::first-letter {
    color: #DC2626 !important;
    font-weight: 700 !important;
}

/* White Card Containers */
.st-key-card_ringkasan,
.st-key-card_wilayah_all,
.st-key-card_kategori,
.st-key-card_sentimen,
.st-key-card_tabel,
.st-key-card_diag_1,
.st-key-card_diag_2,
.st-key-card_analisis_p1,
.st-key-card_analisis_p2 {
    background-color: #FFFFFF !important;
    border: 1px solid #E5E7EB !important;
    border-radius: 14px !important;
    padding: 22px 24px !important;
    box-shadow: 0 1px 2px rgba(17, 24, 39, 0.02) !important;
    overflow: visible !important;
}

/* Dark Forest Green Card (Share of Voice Area 4) */
.st-key-card_sov_dark {
    background: linear-gradient(155deg, #163024 0%, #1D3E2E 100%) !important;
    border: 1px solid #132A1F !important;
    border-radius: 14px !important;
    padding: 22px 24px 16px 24px !important;
    box-shadow: 0 4px 12px rgba(22, 48, 36, 0.12) !important;
}

/* ==========================================================================
   PENYAMAAN TINGGI KARTU BERPASANGAN
   ========================================================================== */
div[data-testid="stHorizontalBlock"]:has(.st-key-card_ringkasan),
div[data-testid="stHorizontalBlock"]:has(.st-key-card_kategori),
div[data-testid="stHorizontalBlock"]:has(.st-key-card_analisis_p1) {
    align-items: stretch !important;
}

div[data-testid="stHorizontalBlock"]:has(.st-key-card_ringkasan) > div,
div[data-testid="stHorizontalBlock"]:has(.st-key-card_kategori) > div,
div[data-testid="stHorizontalBlock"]:has(.st-key-card_analisis_p1) > div {
    display: flex !important;
    flex-direction: column !important;
}

div[data-testid="stHorizontalBlock"]:has(.st-key-card_ringkasan) > div > div,
div[data-testid="stHorizontalBlock"]:has(.st-key-card_kategori) > div > div,
div[data-testid="stHorizontalBlock"]:has(.st-key-card_analisis_p1) > div > div,
div[data-testid="stHorizontalBlock"]:has(.st-key-card_ringkasan) > div > div > div:has(> .st-key-card_ringkasan),
div[data-testid="stHorizontalBlock"]:has(.st-key-card_ringkasan) > div > div > div:has(> .st-key-card_sov_dark),
div[data-testid="stHorizontalBlock"]:has(.st-key-card_kategori) > div > div > div:has(> .st-key-card_kategori),
div[data-testid="stHorizontalBlock"]:has(.st-key-card_kategori) > div > div > div:has(> .st-key-card_sentimen),
div[data-testid="stHorizontalBlock"]:has(.st-key-card_analisis_p1) > div > div > div:has(> .st-key-card_analisis_p1),
div[data-testid="stHorizontalBlock"]:has(.st-key-card_analisis_p1) > div > div > div:has(> .st-key-card_analisis_p2) {
    flex: 1 1 auto !important;
    display: flex !important;
    flex-direction: column !important;
    height: 100% !important;
}

.st-key-card_ringkasan,
.st-key-card_sov_dark,
.st-key-card_kategori,
.st-key-card_sentimen,
.st-key-card_analisis_p1,
.st-key-card_analisis_p2 {
    flex: 1 1 auto !important;
    height: 100% !important;
    display: flex !important;
    flex-direction: column !important;
    justify-content: space-between !important;
}

.st-key-card_ringkasan > div[data-testid="stElementContainer"],
.st-key-card_ringkasan > div[data-testid="stElementContainer"] > div[data-testid="stMarkdown"],
.st-key-card_ringkasan > div[data-testid="stElementContainer"] > div[data-testid="stMarkdown"] > div,
.st-key-card_kategori > div[data-testid="stElementContainer"],
.st-key-card_kategori > div[data-testid="stElementContainer"] > div[data-testid="stMarkdown"],
.st-key-card_kategori > div[data-testid="stElementContainer"] > div[data-testid="stMarkdown"] > div {
    flex: 1 1 auto !important;
    display: flex !important;
    flex-direction: column !important;
    height: 100% !important;
}

/* Tombol Unduh Excel (.xlsx) - Solid Forest Green */
div[data-testid="stDownloadButton"] button {
    background-color: #1B3B2B !important;
    border: 1px solid #1B3B2B !important;
    color: #FFFFFF !important;
    border-radius: 8px !important;
    font-size: 12px !important;
    font-weight: 600 !important;
    padding: 7px 14px !important;
    box-shadow: 0 1px 2px rgba(27, 59, 43, 0.15) !important;
}
div[data-testid="stDownloadButton"] button:hover {
    background-color: #142D20 !important;
    border-color: #142D20 !important;
}
div[data-testid="stDownloadButton"] button p {
    color: #FFFFFF !important;
}

/* Section Headers */
.sec-block-header {
    margin-top: 24px;
    margin-bottom: 12px;
}
.sec-block-title {
    font-size: 18px;
    font-weight: 700;
    color: #111827;
    letter-spacing: -0.25px;
    line-height: 1.25;
}
.sec-block-sub {
    font-size: 12px;
    color: #6B7280;
    margin-top: 2px;
}

/* Baris Region di dalam Card Share of Voice per Region */
.wil-header-row {
    padding: 2px 8px 10px 8px;
    border-bottom: 1px solid #F1F3F2;
    font-size: 14.5px;
    font-weight: 600;
    color: #6B7280;
    white-space: nowrap;
}
.wil-divider {
    border-top: 1px solid #F3F4F6;
    margin: 2px 0;
}

/* Izinkan tooltip Plotly pada bar region tampil di atas bar tanpa terpotong */
.st-key-card_wilayah_all [data-testid="stPlotlyChart"],
.st-key-card_wilayah_all .js-plotly-plot,
.st-key-card_wilayah_all .plot-container,
.st-key-card_wilayah_all .svg-container,
.st-key-card_wilayah_all svg {
    overflow: visible !important;
}

/* Tabel Sentimen Pemberitaan */
.sent-table {
    width: 100%;
    border-collapse: collapse !important;
    border: none !important;
    font-size: 12px !important;
}
.sent-table th {
    padding: 6px 6px 10px 6px !important;
    font-size: 11px !important;
    font-weight: 600 !important;
    color: #6B7280 !important;
    border: none !important;
    border-bottom: 1px solid #E5E7EB !important;
    background: transparent !important;
}
.sent-table td {
    padding: 11px 6px !important;
    border: none !important;
    border-bottom: 1px solid #F3F4F6 !important;
    color: #374151 !important;
}

/* ==========================================================================
   TABEL DAFTAR BERITA — SCROLLABLE KESELURUHAN DENGAN STICKY HEADER
   ========================================================================== */
.news-table-wrap {
    width: 100%;
    max-height: 500px;
    overflow-x: auto;
    overflow-y: auto;
    border-radius: 8px;
}
.news-table {
    width: 100%;
    min-width: 960px;
    table-layout: fixed !important;
    border-collapse: collapse !important;
    border: none !important;
    font-size: 12.5px !important;
}
.news-table thead th {
    position: sticky !important;
    top: 0 !important;
    z-index: 2 !important;
    background-color: #F9FAFB !important;
    color: #6B7280 !important;
    font-weight: 600 !important;
    font-size: 11.5px !important;
    text-align: left !important;
    padding: 0 14px !important;
    height: 42px !important;
    border: none !important;
    border-bottom: 1px solid #E5E7EB !important;
    white-space: nowrap !important;
    overflow: hidden !important;
    text-overflow: ellipsis !important;
    box-sizing: border-box !important;
}
.news-table td {
    padding: 0 14px !important;
    height: 44px !important;
    max-height: 44px !important;
    border: none !important;
    border-bottom: 1px solid #F3F4F6 !important;
    color: #1F2937 !important;
    vertical-align: middle !important;
    white-space: nowrap !important;
    overflow: hidden !important;
    text-overflow: ellipsis !important;
    box-sizing: border-box !important;
}
.news-table tr.data-row:hover td {
    background-color: #F9FAFB !important;
}
.news-link {
    color: #111827 !important;
    text-decoration: none !important;
    font-weight: 500;
}
.news-link:hover {
    color: #1B3B2B !important;
    text-decoration: underline !important;
}
.source-link {
    color: #4B5563 !important;
    text-decoration: none !important;
    font-size: 12px;
}
.source-link:hover {
    color: #111827 !important;
}

/* ==========================================================================
   ANALISIS & STRATEGI MINGGUAN (MATCH DESIGN LANGUAGE)
   ========================================================================== */
.an-headline-box {
    background-color: #F8FAF9;
    border: 1px solid #E5E7EB;
    border-left: 3.5px solid #DC2626;
    padding: 11px 14px;
    border-radius: 0 9px 9px 0;
    font-size: 13px;
    font-weight: 600;
    color: #111827;
    line-height: 1.55;
    margin-bottom: 12px;
}
.an-headline-box.strategy {
    border-left-color: #1B3B2B;
}
.an-bullet-list {
    margin: 0;
    padding-left: 18px;
    color: #374151;
    font-size: 12.5px;
    line-height: 1.65;
}
.an-bullet-list li {
    margin-bottom: 8px;
}
</style>
""",
    unsafe_allow_html=True,
)

# ==============================================================================
# LOAD DATA DARI GOOGLE SHEETS CSV (REQUESTS SESSION + RETRY + VALIDASI)
# ==============================================================================
SHEET_CSV_URL = "https://docs.google.com/spreadsheets/d/e/2PACX-1vR5Y_Pk8R8CQApJ4Qx1XD5Dx7tbS5OC185PQQhji7fY6hp5PTPsV-2wMbnMqZBr5fREJFnjknLHrkGe/pub?gid=1142274170&single=true&output=csv"
ANALYSIS_CSV_URL = "https://docs.google.com/spreadsheets/d/e/2PACX-1vR5Y_Pk8R8CQApJ4Qx1XD5Dx7tbS5OC185PQQhji7fY6hp5PTPsV-2wMbnMqZBr5fREJFnjknLHrkGe/pub?gid=1049030224&single=true&output=csv"


@st.cache_data(ttl=300, max_entries=10, show_spinner=False)
def _load_data_cached(url):
  df = _read_csv_with_timeout(url, timeout=(5, 20), max_retries=2)
  df.columns = [str(c).strip().lower() for c in df.columns]

  col_map = {}
  for c in df.columns:
    if "judul" in c and "judul berita" not in df.columns:
      col_map[c] = "judul berita"
    elif "link" in c and "link berita" not in df.columns:
      col_map[c] = "link berita"
    elif "kategori" in c and "kategori berita" not in df.columns:
      col_map[c] = "kategori berita"
    elif "sentimen" in c and "sentiment" not in df.columns:
      col_map[c] = "sentiment"
  if col_map:
    df = df.rename(columns=col_map)

  if "tanggal" in df.columns:
    df["tanggal"] = pd.to_datetime(df["tanggal"], errors="coerce")
  else:
    df["tanggal"] = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")

  if "operator" in df.columns:
    df["operator"] = df["operator"].apply(normalize_operator)
  else:
    df["operator"] = "Lainnya"

  if "wilayah" in df.columns:
    df["wilayah"] = df["wilayah"].apply(normalize_wilayah)
  else:
    df["wilayah"] = "-"

  if "kategori berita" not in df.columns:
    df["kategori berita"] = "Corporate Image"
  else:
    df["kategori berita"] = df["kategori berita"].apply(normalize_kategori)

  if "sentiment" not in df.columns:
    df["sentiment"] = "Positif"
  else:
    df["sentiment"] = df["sentiment"].fillna("Positif").astype(str).str.strip().str.capitalize()

  return df


def load_data(url):
  try:
    return _load_data_cached(url)
  except Exception as e:
    st.error(f"Gagal memuat data spreadsheet ({type(e).__name__}): {e}")
    return _empty_news_df()


@st.cache_data(ttl=300, max_entries=10, show_spinner=False)
def _load_weekly_analysis_cached(url):
  df_an = _read_csv_with_timeout(url, timeout=(5, 20), max_retries=2)
  df_an.columns = [str(c).strip().lower() for c in df_an.columns]
  if not df_an.empty:
    row = df_an.iloc[0]
    p1_head = _safe_cell_str(row.get("poin1_headline"))
    p1_bul = _safe_cell_str(row.get("poin1_bullets"))
    p2_head = _safe_cell_str(row.get("poin2_headline"))
    p2_bul = _safe_cell_str(row.get("poin2_bullets"))
    if p1_head or p1_bul or p2_head or p2_bul:
      return {
          "periode": _safe_cell_str(row.get("periode"), default="-"),
          "updated_at": _safe_cell_str(row.get("updated_at"), default="-"),
          "p1_headline": p1_head,
          "p1_bullets": [b.strip() for b in p1_bul.split("\n") if b.strip()],
          "p2_headline": p2_head,
          "p2_bullets": [b.strip() for b in p2_bul.split("\n") if b.strip()],
      }
  return None


def load_weekly_analysis(url):
  try:
    res = _load_weekly_analysis_cached(url)
    if res is not None:
      return res
  except Exception as e:
    st.toast(f"Gagal memuat Analisis_Mingguan: {e}", icon="⚠️")
  return {
      "periode": "7 Hari Terakhir",
      "updated_at": "-",
      "p1_headline": (
          "Kategori utama dan fokus judul tiap operator (7 hari terakhir)."
      ),
      "p1_bullets": [
          "**Status Sinkronisasi:** Jalankan fungsi"
          " generateAnalisisMingguanPamasuka di Google Apps Script untuk"
          " mengisi tab Analisis_Mingguan."
      ],
      "p2_headline": (
          "Prioritas penguatan kategori dari data berita murni kompetitor."
      ),
      "p2_bullets": [
          "**Langkah Berikutnya:** Pastikan tab Analisis_Mingguan sudah"
          " memiliki header periode, updated_at, poin1_headline,"
          " poin1_bullets, poin2_headline, dan poin2_bullets."
      ],
  }


df = load_data(SHEET_CSV_URL)
weekly_analysis = load_weekly_analysis(ANALYSIS_CSV_URL)

# ==============================================================================
# 1. TOP BRAND BAR + FILTER BAR (STICKY FULL-WIDTH)
# ==============================================================================
with fixed_navbar_container(y=0):
  st.markdown(
      '<div style="display:flex;justify-content:space-between;align-items:center;padding-bottom:9px;margin-bottom:9px;border-bottom:1px solid #F1F3F2;">'
      '<div style="display:flex;align-items:center;gap:10px;">'
      '<div style="width:24px;height:24px;background:#DC2626;border-radius:6px;display:flex;align-items:center;justify-content:center;">'
      '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">'
      '<line x1="18" y1="20" x2="18" y2="10"></line>'
      '<line x1="12" y1="20" x2="12" y2="4"></line>'
      '<line x1="6" y1="20" x2="6" y2="14"></line>'
      '</svg></div>'
      '<span style="font-size:14px;font-weight:700;color:#111827;">Telkomsel</span>'
      '<span style="color:#D1D5DB;font-size:14px;">|</span>'
      '<span style="font-size:13px;font-weight:500;color:#6B7280;">Media Monitoring</span>'
      '</div>'
      '<div style="background:#E8EFEA;border:1px solid #D5E2DA;border-radius:6px;padding:3px 10px;font-size:10px;font-weight:700;color:#1B3B2B;letter-spacing:0.6px;">AREA 4 / PAMASUKA</div>'
      '</div>',
      unsafe_allow_html=True,
  )

  f_col1, f_col2, f_col3, f_col4 = st.columns([2.25, 1.45, 2.75, 1.35])

  with f_col1:
    st.markdown(
        '<div style="font-size:11px;font-weight:500;color:#6B7280;margin-bottom:4px;">Region</div>',
        unsafe_allow_html=True,
    )
    with st.container(key="wilayah_wrap"):
      pilihan_wilayah = st.radio(
          "Region",
          ["Area 4", "Sulawesi", "Kalimantan", "Puma"],
          key="filter_wilayah",
          horizontal=True,
          on_change=on_navbar_filter_change,
          label_visibility="collapsed",
      )

  with f_col2:
    st.markdown(
        '<div style="font-size:11px;font-weight:500;color:#6B7280;margin-bottom:4px;">Periode</div>',
        unsafe_allow_html=True,
    )
    periode = st.date_input(
        "Periode",
        key="filter_periode",
        format="DD/MM/YYYY",
        on_change=on_navbar_filter_change,
        label_visibility="collapsed",
    )

  with f_col3:
    st.markdown(
        '<div style="font-size:11px;font-weight:500;color:#6B7280;margin-bottom:4px;">Operator</div>',
        unsafe_allow_html=True,
    )
    c_op1, c_op2, c_op3, c_op4 = st.columns(4, gap="small")
    with c_op1:
      with st.container(key="chk_wrap_tsel"):
        chk_tsel = st.checkbox(
            "Telkomsel", key="op_telkomsel", on_change=on_navbar_filter_change
        )
    with c_op2:
      with st.container(key="chk_wrap_xl"):
        chk_xl = st.checkbox(
            "XLSmart", key="op_xlsmart", on_change=on_navbar_filter_change
        )
    with c_op3:
      with st.container(key="chk_wrap_isat"):
        chk_isat = st.checkbox(
            "Indosat", key="op_indosat", on_change=on_navbar_filter_change
        )
    with c_op4:
      with st.container(key="chk_wrap_other"):
        chk_other = st.checkbox(
            "Lainnya", key="op_lainnya", on_change=on_navbar_filter_change
        )

    operators = []
    if chk_tsel:
      operators.append("Telkomsel")
    if chk_xl:
      operators.append("XLSmart")
    if chk_isat:
      operators.append("Indosat")
    if chk_other:
      operators.append("Lainnya")

  with f_col4:
    st.markdown(
        '<div style="font-size:11px;color:transparent;margin-bottom:4px;">&nbsp;</div>',
        unsafe_allow_html=True,
    )
    act_c1, act_c2 = st.columns([1.15, 0.95], gap="small")
    with act_c1:
      st.button("↩ Urungkan", on_click=go_back, use_container_width=True, key="btn_back")
    with act_c2:
      st.button("↻ Reset", on_click=reset_filters, use_container_width=True, key="btn_reset")

save_current_state()

# Kompensasi ruang vertikal untuk sticky navbar
st.markdown('<div class="navbar-spacer"></div>', unsafe_allow_html=True)

# ==============================================================================
# PROSES FILTERING DATA
# ==============================================================================
# 0. Data yang HANYA difilter berdasarkan tanggal (Donut Area 4 & grafik diagnostik)
df_date_only = df.copy()
selected_start, selected_end = None, None
if isinstance(periode, (list, tuple)) and len(periode) == 2:
  d0 = pd.to_datetime(periode[0]).normalize()
  d1 = pd.to_datetime(periode[1]).normalize()
  selected_start, selected_end = (d0, d1) if d0 <= d1 else (d1, d0)
elif isinstance(periode, (list, tuple)) and len(periode) == 1:
  selected_start = selected_end = pd.to_datetime(periode[0]).normalize()
elif periode:
  selected_start = selected_end = pd.to_datetime(periode).normalize()

if "tanggal" in df_date_only.columns and not df_date_only.empty and selected_start is not None:
  tgl_day = df_date_only["tanggal"].dt.normalize()
  df_date_only = df_date_only[(tgl_day >= selected_start) & (tgl_day <= selected_end)]

# Label periode aktif
if selected_start is not None and selected_end is not None:
  p_start = fmt_indo_date(selected_start)
  p_end = fmt_indo_date(selected_end)
  periode_ringkasan_text = p_start if p_start == p_end else f"{p_start} – {p_end}"
else:
  periode_ringkasan_text = "Semua periode"

# 1. Data terfilter penuh (mengikuti Region + Periode + Operator)
df_filtered = df_date_only.copy()
if pilihan_wilayah != "Area 4" and "wilayah" in df_filtered.columns:
  df_filtered = df_filtered[
      df_filtered["wilayah"].str.strip().str.lower() == pilihan_wilayah.lower()
  ]
df_filtered = df_filtered[df_filtered["operator"].isin(operators)]

# 2. Data batang komposisi Share of Voice per Region
if st.session_state.slice_active:
  df_wilayah_comp = df_date_only.copy()
else:
  df_wilayah_comp = df_date_only[df_date_only["operator"].isin(operators)].copy()

# ==============================================================================
# 2. PAGE TITLE & CAKUPAN PILL
# ==============================================================================
st.markdown(
    '<div style="display:flex;justify-content:space-between;align-items:flex-end;flex-wrap:wrap;gap:12px;margin-bottom:20px;">'
    '<div>'
    '<div style="font-size:10.5px;font-weight:700;letter-spacing:0.9px;color:#2E5A44;text-transform:uppercase;margin-bottom:4px;">DASBOR PEMANTAUAN MEDIA</div>'
    '<div style="font-size:29px;font-weight:800;color:#111827;letter-spacing:-0.6px;line-height:1.15;margin-bottom:5px;">DASHBOARD MONITA AREA 4</div>'
    '<div style="font-size:13px;color:#6B7280;">Pantau eksposur operator, bandingkan region, dan telusuri sumber berita.</div>'
    '</div>'
    '<div style="background:#FFFFFF;border:1px solid #E5E7EB;border-radius:999px;padding:6px 14px;font-size:12px;font-weight:500;color:#374151;display:inline-flex;align-items:center;gap:6px;box-shadow:0 1px 2px rgba(17,24,39,0.02);">'
    '<span style="color:#2E5A44;font-size:13px;">◎</span>'
    '<span>Sulawesi · Kalimantan · Papua &amp; Maluku</span>'
    '</div>'
    '</div>',
    unsafe_allow_html=True,
)

# ==============================================================================
# 3. BARIS UTAMA: RINGKASAN PEMBERITAAN (55%) + SHARE OF VOICE DARK CARD (45%)
# ==============================================================================
col_ringkasan, col_sov_dark = st.columns([55, 45])

total_berita = len(df_filtered)
op_counts_filtered = {
    op: int((df_filtered["operator"] == op).sum()) for op in OPERATOR_ORDER
}

if total_berita > 0:
  top_op = max(OPERATOR_ORDER, key=lambda o: op_counts_filtered[o])
  top_val = op_counts_filtered[top_op]
  top_callout_text = f"{top_op} · {fmt_pct(top_val, total_berita)} dari total"
  hl_bg, hl_border, hl_title_c, hl_val_c = OPERATOR_HIGHLIGHT_STYLES.get(
      top_op, ("#F8FAFC", "#E2E8F0", "#475569", "#334155")
  )
else:
  top_callout_text = "Tidak ada data pada filter"
  hl_bg, hl_border, hl_title_c, hl_val_c = ("#F8FAFC", "#E2E8F0", "#64748B", "#475569")

with col_ringkasan:
  with st.container(border=True, key="card_ringkasan"):
    mini_cols_html = [
        '<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:14px;padding-top:22px;padding-bottom:6px;border-top:1px solid #F1F3F2;">'
    ]
    for op in OPERATOR_ORDER:
      cnt = op_counts_filtered[op]
      dot = OPERATOR_COLORS.get(op.lower(), "#94A3B8")
      pct_s = fmt_pct(cnt, total_berita)
      mini_cols_html.append(
          f'<div>'
          f'<div style="display:flex;align-items:center;gap:6px;font-size:12px;color:#6B7280;margin-bottom:7px;">'
          f'<span style="width:7px;height:7px;border-radius:50%;background:{dot};display:inline-block;"></span>'
          f'<span>{op}</span>'
          f'</div>'
          f'<div>'
          f'<span style="font-size:24px;font-weight:700;color:#111827;">{fmt_int(cnt)}</span>'
          f'<span style="font-size:11.5px;color:#9CA3AF;margin-left:6px;">{pct_s}</span>'
          f'</div>'
          f'</div>'
      )
    mini_cols_html.append("</div>")

    st.markdown(
        f'<div style="flex:1;height:100%;display:flex;flex-direction:column;justify-content:space-between;padding:2px 0;">'
        f'<div>'
        f'<div style="font-size:16.5px;font-weight:700;color:#111827;line-height:1.25;">Ringkasan pemberitaan</div>'
        f'<div style="font-size:12px;color:#6B7280;margin-top:4px;">Periode: {escape_html(periode_ringkasan_text)}</div>'
        f'</div>'
        f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:14px;padding:22px 0;">'
        f'<div>'
        f'<span style="font-size:50px;font-weight:800;color:#111827;letter-spacing:-1.2px;line-height:1;">{fmt_int(total_berita)}</span>'
        f'<span style="font-size:14px;color:#6B7280;margin-left:9px;">total berita</span>'
        f'</div>'
        f'<div style="background:{hl_bg};border:1px solid {hl_border};border-radius:11px;padding:13px 18px;text-align:right;">'
        f'<div style="font-size:9.5px;font-weight:700;letter-spacing:0.6px;color:{hl_title_c};text-transform:uppercase;margin-bottom:3px;">OPERATOR TERBANYAK</div>'
        f'<div style="font-size:13px;font-weight:700;color:{hl_val_c};">{top_callout_text}</div>'
        f'</div>'
        f'</div>'
        f'{"".join(mini_cols_html)}'
        f'</div>',
        unsafe_allow_html=True,
    )

with col_sov_dark:
  with st.container(border=True, key="card_sov_dark"):
    active_op = st.session_state.slice_op if st.session_state.slice_active else None
    active_reg = st.session_state.slice_region if st.session_state.slice_active else None

    total_area_date = len(df_date_only)
    counts_area = df_date_only["operator"].value_counts()

    donut_hl_op = active_op if (active_op and active_reg == "Area 4") else None

    header_badge_html = ""
    if donut_hl_op:
      c_sel = int(counts_area.get(donut_hl_op, 0))
      dot_sel = OPERATOR_COLORS.get(donut_hl_op.lower(), "#94A3B8")
      header_badge_html = (
          f'<div style="background:rgba(255,255,255,0.10);border:1px solid rgba(255,255,255,0.18);border-radius:7px;padding:4px 10px;font-size:11px;color:#F8FAFC;display:flex;align-items:center;gap:6px;">'
          f'<span style="width:7px;height:7px;border-radius:50%;background:{dot_sel};display:inline-block;"></span>'
          f'<span><b>{donut_hl_op}</b> · {fmt_int(c_sel)} berita ({fmt_pct(c_sel, total_area_date)})</span>'
          f'</div>'
      )

    st.markdown(
        f'<div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:4px;gap:8px;">'
        f'<div>'
        f'<div style="font-size:9.5px;font-weight:700;letter-spacing:0.8px;color:#94B8A5;text-transform:uppercase;margin-bottom:3px;">AREA 4</div>'
        f'<div style="font-size:17px;font-weight:700;color:#FFFFFF;">Share of voice</div>'
        f'</div>'
        f'{header_badge_html}'
        f'</div>',
        unsafe_allow_html=True,
    )

    labels_sov, values_sov, colors_sov = get_sorted_donut_data(df_date_only["operator"])

    if donut_hl_op:
      pulls_sov = [0.06 if lbl == donut_hl_op else 0.0 for lbl in labels_sov]
      opacities_sov = [1.0 if lbl == donut_hl_op else 0.28 for lbl in labels_sov]
      center_val = int(counts_area.get(donut_hl_op, 0))
      center_sub = f"{donut_hl_op} ({fmt_pct(center_val, total_area_date)})"
    else:
      pulls_sov = [0.0 for _ in labels_sov]
      opacities_sov = [1.0 for _ in labels_sov]
      center_val = total_area_date
      center_sub = "total berita"

    rgba_colors = []
    for hex_c, op_val in zip(colors_sov, opacities_sov):
      h = hex_c.lstrip("#")
      r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
      rgba_colors.append(f"rgba({r},{g},{b},{op_val})")

    fig_height = 280
    margin_t, margin_b, margin_l, margin_r = 4, 4, 2, 2
    inner_h = fig_height - margin_t - margin_b
    ref_inner_w = 528.0

    domain_x0, domain_x1 = 0.25, 0.75
    domain_y0, domain_y1 = 0.08, 0.90
    donut_cx = (domain_x0 + domain_x1) / 2.0
    donut_cy = (domain_y0 + domain_y1) / 2.0
    r_y = (domain_y1 - domain_y0) / 2.0
    r_x = (r_y * inner_h) / ref_inner_w

    callout_shapes = []
    callout_annotations = [
        dict(
            text=(
                f"<b style='color:#FFFFFF;'>{fmt_int(center_val)}</b><br>"
                f"<span style='font-size:11px; color:#94B8A5;'>{center_sub}</span>"
            ),
            x=donut_cx,
            y=donut_cy,
            xref="paper",
            yref="paper",
            xanchor="center",
            yanchor="middle",
            showarrow=False,
            font=dict(size=26, color="#FFFFFF", family="Inter"),
        )
    ]

    if total_area_date > 0:
      sum_vals = sum(values_sov) or 1
      cum_frac = 0.0
      slice_items = []

      for lbl, val, hex_c, op_val in zip(labels_sov, values_sov, colors_sov, opacities_sov):
        frac = val / sum_vals
        mid_frac = cum_frac + (frac / 2.0)
        cum_frac += frac

        theta = (math.pi / 2.0) - (2.0 * math.pi * mid_frac)
        cos_t = math.cos(theta)
        sin_t = math.sin(theta)
        side = "right" if cos_t >= 0 else "left"

        slice_items.append({
            "label": lbl,
            "val": val,
            "pct_str": fmt_pct(val, total_area_date),
            "line_hex": get_donut_line_color(lbl, hex_c),
            "opacity": op_val,
            "mid_frac": mid_frac,
            "cos_t": cos_t,
            "sin_t": sin_t,
            "side": side,
            "flipped": False,
        })

      right_items = [it for it in slice_items if it["side"] == "right"]
      left_items = [it for it in slice_items if it["side"] == "left"]
      if len(slice_items) >= 3 and len(right_items) == 1 and len(left_items) >= 2:
        top_left_candidate = max(left_items, key=lambda it: it["mid_frac"])
        if top_left_candidate["mid_frac"] >= 0.94:
          top_left_candidate["side"] = "right"
          top_left_candidate["flipped"] = True

      def resolve_side_y(items, min_y=0.09, max_y=0.94, min_gap=0.22):
        if not items:
          return
        for it in items:
          raw_y = donut_cy + (1.06 * r_y * it["sin_t"])
          if it["flipped"]:
            raw_y = max(raw_y, donut_cy + r_y + 0.025)
          it["y_elbow"] = max(min_y, min(max_y, raw_y))
        items.sort(key=lambda it: it["y_elbow"], reverse=True)
        for i in range(1, len(items)):
          if items[i - 1]["y_elbow"] - items[i]["y_elbow"] < min_gap:
            items[i]["y_elbow"] = items[i - 1]["y_elbow"] - min_gap
        if items[-1]["y_elbow"] < min_y:
          shift = min_y - items[-1]["y_elbow"]
          for it in items:
            it["y_elbow"] = min(max_y, it["y_elbow"] + shift)
        for i in range(len(items) - 2, -1, -1):
          if items[i]["y_elbow"] - items[i + 1]["y_elbow"] < min_gap:
            items[i]["y_elbow"] = min(max_y, items[i + 1]["y_elbow"] + min_gap)

      resolve_side_y([it for it in slice_items if it["side"] == "right"])
      resolve_side_y([it for it in slice_items if it["side"] == "left"])

      x_end_right = 0.78
      x_end_left = 0.22

      for it in slice_items:
        x0 = donut_cx + (0.87 * r_x * it["cos_t"])
        y0 = donut_cy + (0.87 * r_y * it["sin_t"])
        y_el = it["y_elbow"]

        if it["flipped"]:
          x_bend = donut_cx + 0.015
        else:
          x_bend = donut_cx + (1.06 * r_x * it["cos_t"])

        dy_norm = (y_el - donut_cy) / r_y
        if abs(dy_norm) < 1.05:
          min_dx = r_x * math.sqrt(max(0.0, 1.03**2 - dy_norm**2)) + 0.008
          if it["side"] == "right":
            x_bend = max(x_bend, donut_cx + min_dx)
          else:
            x_bend = min(x_bend, donut_cx - min_dx)

        if it["side"] == "right":
          x_bend = min(x_bend, x_end_right - 0.018)
          x_end = x_end_right
          x_anchor = "left"
          txt_align = "left"
          x_shift = 4
        else:
          x_bend = max(x_bend, x_end_left + 0.018)
          x_end = x_end_left
          x_anchor = "right"
          txt_align = "right"
          x_shift = -4

        lh = it["line_hex"].lstrip("#")
        lr, lg, lb = int(lh[0:2], 16), int(lh[2:4], 16), int(lh[4:6], 16)
        line_rgba = f"rgba({lr},{lg},{lb},{it['opacity']})"
        name_rgba = f"rgba(248,250,252,{it['opacity']})"
        sub_rgba = f"rgba(184,208,194,{it['opacity']})"

        callout_shapes.append(
            dict(
                type="path",
                xref="paper",
                yref="paper",
                path=(
                    f"M {x0:.4f},{y0:.4f} "
                    f"L {x_bend:.4f},{y_el:.4f} "
                    f"L {x_end:.4f},{y_el:.4f}"
                ),
                line=dict(color=line_rgba, width=1.0),
                layer="below",
            )
        )
        callout_annotations.append(
            dict(
                x=x_end,
                y=y_el,
                xref="paper",
                yref="paper",
                xanchor=x_anchor,
                yanchor="middle",
                xshift=x_shift,
                align=txt_align,
                showarrow=False,
                text=(
                    f"<b style='color:{name_rgba};font-size:10px;'>{it['label']}</b><br>"
                    f"<span style='color:{sub_rgba};font-size:8.5px;'>"
                    f"{fmt_int(it['val'])} · {it['pct_str']}</span>"
                ),
                font=dict(family="Inter"),
            )
        )

    fig_sov = go.Figure(
        data=[
            go.Pie(
                labels=labels_sov,
                values=values_sov,
                customdata=labels_sov,
                domain=dict(x=[domain_x0, domain_x1], y=[domain_y0, domain_y1]),
                hole=0.60,
                pull=pulls_sov,
                marker=dict(
                    colors=rgba_colors,
                    line=dict(color="#193528", width=2.5),
                ),
                textinfo="none",
                hovertemplate="<b>%{label}</b><br>%{value} berita (%{percent})<extra></extra>",
                sort=False,
                direction="clockwise",
                rotation=0,
            )
        ]
    )

    fig_sov.update_layout(
        showlegend=False,
        clickmode="event+select",
        margin=dict(t=margin_t, b=margin_b, l=margin_l, r=margin_r),
        height=fig_height,
        shapes=callout_shapes,
        annotations=callout_annotations,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        hoverlabel=dict(
            bgcolor="#111827",
            font_size=11.5,
            font_family="Inter",
            font_color="#FFFFFF",
        ),
    )

    sel_sov = st.plotly_chart(
        fig_sov,
        use_container_width=True,
        key=f"chart_sov_dark_{st.session_state.chart_nonce}",
        on_select="rerun",
        selection_mode="points",
        config={"displayModeBar": False},
    )
    if (
        sel_sov
        and "selection" in sel_sov
        and sel_sov["selection"]["points"]
        and total_area_date > 0
    ):
      pt = sel_sov["selection"]["points"][0]
      clicked_donut_op = pt.get("label") or pt.get("customdata")
      if not clicked_donut_op:
        p_num = pt.get("point_number")
        if p_num is None:
          p_num = pt.get("pointIndex")
        if p_num is not None and 0 <= int(p_num) < len(labels_sov):
          clicked_donut_op = labels_sov[int(p_num)]
      if clicked_donut_op:
        queue_slice_selection(clicked_donut_op, region_name="Area 4")

# ==============================================================================
# 4. SECTION: SHARE OF VOICE PER REGION (BATANG GEMUK + PERSEN DI SLICE + KATEGORI)
# ==============================================================================
st.markdown(
    '<div class="sec-block-header">'
    '<div class="sec-block-title">Share of voice per region</div>'
    '<div class="sec-block-sub">Bandingkan komposisi operator dan volume berita antarregion. Klik potongan batang untuk menyorot operator &amp; region.</div>'
    '</div>',
    unsafe_allow_html=True,
)

with st.container(border=True, key="card_wilayah_all"):
  active_op = st.session_state.slice_op if st.session_state.slice_active else None
  active_reg = st.session_state.slice_region if st.session_state.slice_active else None

  if active_op and active_reg:
    if active_reg == "Area 4":
      df_hl_scope = df_wilayah_comp
      scope_label = "Seluruh Region (Area 4)"
    else:
      df_hl_scope = df_wilayah_comp[
          df_wilayah_comp["wilayah"].str.lower() == active_reg.lower()
      ]
      scope_label = active_reg
    tot_scope = len(df_hl_scope)
    cnt_scope = int((df_hl_scope["operator"] == active_op).sum())
    hl_p_bg, hl_p_fg = OPERATOR_PILL_STYLES.get(active_op, ("#F1F5F9", "#334155"))
    dot_op = OPERATOR_COLORS.get(active_op.lower(), "#94A3B8")

    st.markdown(
        f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;background:#F8FAF9;border:1px solid #E5E7EB;border-radius:9px;padding:7px 12px;margin-bottom:10px;font-size:12px;">'
        f'<div style="display:flex;align-items:center;gap:8px;color:#374151;">'
        f'<span style="width:8px;height:8px;border-radius:50%;background:{dot_op};display:inline-block;"></span>'
        f'<span>Sorotan aktif: <b style="color:#111827;">{active_op}</b> di <b style="color:#111827;">{scope_label}</b></span>'
        f'<span style="background:{hl_p_bg};color:{hl_p_fg};font-weight:700;padding:2px 8px;border-radius:6px;font-size:14.5px;">'
        f'{fmt_int(cnt_scope)} berita ({fmt_pct(cnt_scope, tot_scope)})'
        f'</span>'
        f'</div>'
        f'<span style="font-size:14.5px;color:#6B7280;">Klik ulang slice yang sama untuk menampilkan semua operator</span>'
        f'</div>',
        unsafe_allow_html=True,
    )

  h1, h2, h3, h4, h5, h6, h7 = st.columns(REGION_TABLE_COLS)
  with h1:
    st.markdown('<div class="wil-header-row">Region</div>', unsafe_allow_html=True)
  with h2:
    st.markdown('<div class="wil-header-row" style="text-align:right;">Berita</div>', unsafe_allow_html=True)
  with h3:
    st.markdown('<div class="wil-header-row">Komposisi share of voice</div>', unsafe_allow_html=True)
  with h4:
    st.markdown('<div class="wil-header-row" style="text-align:center;">Corporate Image</div>', unsafe_allow_html=True)
  with h5:
    st.markdown('<div class="wil-header-row" style="text-align:center;">Network</div>', unsafe_allow_html=True)
  with h6:
    st.markdown('<div class="wil-header-row" style="text-align:center;">Sales</div>', unsafe_allow_html=True)
  with h7:
    st.markdown('<div class="wil-header-row" style="text-align:center;">Others</div>', unsafe_allow_html=True)

  wil_specs = [
      ("Sulawesi", ""),
      ("Kalimantan", ""),
      ("Puma", "Papua & Maluku"),
  ]

  for idx_w, (wil_name, wil_sub) in enumerate(wil_specs):
    if idx_w > 0:
      st.markdown('<div class="wil-divider"></div>', unsafe_allow_html=True)

    df_w = (
        df_wilayah_comp[df_wilayah_comp["wilayah"].str.lower() == wil_name.lower()]
        if "wilayah" in df_wilayah_comp.columns
        else df_wilayah_comp.iloc[0:0]
    )
    tot_w = len(df_w)
    op_c = {op: int((df_w["operator"] == op).sum()) for op in OPERATOR_ORDER}

    # Kuantitas kategori berita mengikuti checkbox operator aktif
    df_w_cat = df_w[df_w["operator"].isin(operators)]
    cat_c = {cat: int((df_w_cat["kategori berita"] == cat).sum()) for cat in REGION_CAT_ORDER}
    max_cat_w = max(cat_c.values()) if cat_c else 0

    r1, r2, r3, r4, r5, r6, r7 = st.columns(REGION_TABLE_COLS)

    with r1:
      sub_html = (
          f'<div style="font-size:10.5px;color:#9CA3AF;font-weight:400;line-height:1.15;margin-top:2px;">{wil_sub}</div>'
          if wil_sub
          else ""
      )
      pad_top = "18px" if wil_sub else "26px"
      st.markdown(
          f'<div style="padding-top:{pad_top};padding-left:8px;">'
          f'<div style="font-size:17px;font-weight:700;color:#111827;line-height:1.25;">{wil_name}</div>'
          f'{sub_html}'
          f'</div>',
          unsafe_allow_html=True,
      )

    with r2:
      st.markdown(
          f'<div style="padding-top:26px;padding-right:8px;text-align:right;font-size:17px;font-weight:700;color:#111827;">{fmt_int(tot_w)}</div>',
          unsafe_allow_html=True,
      )

    with r3:
      fig_bar = go.Figure()
      bar_shapes = []
      bar_annotations = []
      bar_y0, bar_y1 = 0.15, 0.85

      if tot_w > 0:
        non_zero_ops = [op for op in OPERATOR_ORDER if op_c[op] > 0]
        cum_pct = 0.0
        for op in OPERATOR_ORDER:
          c_val = op_c[op]
          pct_val = (c_val / tot_w) * 100
          pct_str = fmt_pct(c_val, tot_w)
          base_hex = OPERATOR_COLORS.get(op.lower(), "#94A3B8")

          if active_op:
            if active_reg == "Area 4":
              is_highlighted = op == active_op
            else:
              is_highlighted = (wil_name == active_reg) and (op == active_op)
            seg_opacity = 1.0 if is_highlighted else 0.25
          else:
            seg_opacity = 1.0

          h = base_hex.lstrip("#")
          rr, gg, bb = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
          fill_rgba = f"rgba({rr},{gg},{bb},{seg_opacity})"

          mid_x = cum_pct + (pct_val / 2.0)

          # Bar transparan selebar segmen untuk hover penuh & klik pilih operator
          fig_bar.add_trace(
              go.Bar(
                  name=op,
                  x=[mid_x],
                  y=[bar_y1 - bar_y0],
                  base=[bar_y0],
                  width=[pct_val],
                  marker=dict(color="rgba(0,0,0,0)", line=dict(width=0)),
                  customdata=[[op, fmt_int(c_val), pct_str, wil_name]],
                  hovertemplate=(
                      "<b>%{customdata[3]} · %{customdata[0]}</b>: "
                      "%{customdata[1]} berita (%{customdata[2]})"
                      "<extra></extra>"
                  ),
                  showlegend=False,
              )
          )

          if c_val > 0:
            is_first_nz = op == non_zero_ops[0]
            is_last_nz = op == non_zero_ops[-1]
            gap_l = 0.0 if is_first_nz else 0.22
            gap_r = 0.0 if is_last_nz else 0.22
            seg_x0 = cum_pct + gap_l
            seg_x1 = max(seg_x0 + 0.3, cum_pct + pct_val - gap_r)

            svg_path = build_rounded_segment_path(
                seg_x0,
                seg_x1,
                bar_y0,
                bar_y1,
                round_left=is_first_nz,
                round_right=is_last_nz,
            )
            bar_shapes.append(
                dict(
                    type="path",
                    path=svg_path,
                    fillcolor=fill_rgba,
                    line=dict(width=0),
                    layer="above",
                )
            )

            # Tampilkan persentase di dalam slice bila ruang cukup (>= 7,5%)
            if pct_val >= 7.5:
              inside_lbl = "100%" if pct_val >= 99.95 else f"{pct_val:.1f}%".replace(".", ",")
              if seg_opacity < 0.5:
                lbl_color = "rgba(31,41,55,0.55)"
              elif op == "Indosat":
                lbl_color = "#111827"
              else:
                lbl_color = "#FFFFFF"

              bar_annotations.append(
                  dict(
                      x=(seg_x0 + seg_x1) / 2.0,
                      y=(bar_y0 + bar_y1) / 2.0,
                      xref="x",
                      yref="y",
                      text=f"<b>{inside_lbl}</b>",
                      showarrow=False,
                      xanchor="center",
                      yanchor="middle",
                      font=dict(size=10, color=lbl_color, family="Inter"),
                  )
              )
          cum_pct += pct_val
      else:
        fig_bar.add_trace(
            go.Bar(
                name="Kosong",
                x=[50],
                y=[bar_y1 - bar_y0],
                base=[bar_y0],
                width=[100],
                marker=dict(color="rgba(0,0,0,0)"),
                hoverinfo="skip",
                showlegend=False,
            )
        )
        bar_shapes.append(
            dict(
                type="path",
                path=build_rounded_segment_path(0, 100, bar_y0, bar_y1, True, True),
                fillcolor="#E5E7EB",
                line=dict(width=0),
                layer="above",
            )
        )

      fig_bar.update_layout(
          barmode="overlay",
          clickmode="event+select",
          height=64,
          margin=dict(t=14, b=10, l=2, r=6),
          shapes=bar_shapes,
          annotations=bar_annotations,
          paper_bgcolor="rgba(0,0,0,0)",
          plot_bgcolor="rgba(0,0,0,0)",
          xaxis=dict(
              range=[0, 100],
              showgrid=False,
              showticklabels=False,
              zeroline=False,
              fixedrange=True,
          ),
          yaxis=dict(
              range=[0, 1.0],
              showgrid=False,
              showticklabels=False,
              zeroline=False,
              fixedrange=True,
          ),
          hoverlabel=dict(
              bgcolor="#111827",
              font_size=11.5,
              font_family="Inter",
              font_color="#FFFFFF",
              align="auto",
          ),
      )

      sel_bar = st.plotly_chart(
          fig_bar,
          use_container_width=True,
          key=f"chart_bar_{wil_name.lower()}_{st.session_state.chart_nonce}",
          on_select="rerun",
          selection_mode="points",
          config={"displayModeBar": False},
      )
      if (
          sel_bar
          and "selection" in sel_bar
          and sel_bar["selection"]["points"]
          and tot_w > 0
      ):
        pt_b = sel_bar["selection"]["points"][0]
        click_x = pt_b.get("x", None)
        if click_x is not None:
          running_x = 0.0
          chosen_op = None
          for op in OPERATOR_ORDER:
            seg_w = (op_c[op] / tot_w) * 100
            if running_x <= float(click_x) <= running_x + seg_w + 0.01 and seg_w > 0:
              chosen_op = op
              break
            running_x += seg_w
          if chosen_op:
            queue_slice_selection(chosen_op, region_name=wil_name)

    for col_cell, cat_name in zip([r4, r5, r6, r7], REGION_CAT_ORDER):
      with col_cell:
        c_val = cat_c[cat_name]
        cnt_txt = fmt_int(c_val)
        if max_cat_w > 0 and c_val == max_cat_w:
          st.markdown(
              f'<div style="padding-top:22px;text-align:center;">'
              f'<span style="background:#F1F5F9;border:1px solid #E2E8F0;color:#334155;font-size:15px;font-weight:700;padding:3px 10px;border-radius:6px;display:inline-block;">{cnt_txt}</span>'
              f'</div>',
              unsafe_allow_html=True,
          )
        else:
          st.markdown(
              f'<div style="padding-top:26px;text-align:center;font-size:16px;color:#374151;">{cnt_txt}</div>',
              unsafe_allow_html=True,
          )

# ==============================================================================
# 5. SECTION: PROFIL PEMBERITAAN (KATEGORI BERITA & SENTIMEN PEMBERITAAN)
# ==============================================================================
st.markdown(
    '<div class="sec-block-header">'
    '<div class="sec-block-title">Profil pemberitaan</div>'
    '<div class="sec-block-sub">Kategori berita dan sentimen untuk cakupan yang dipilih.</div>'
    '</div>',
    unsafe_allow_html=True,
)

p_col1, p_col2 = st.columns(2)

# --- KIRI: KATEGORI BERITA ---
with p_col1:
  with st.container(border=True, key="card_kategori"):
    cat_counts = df_filtered["kategori berita"].value_counts()
    cat_labels = ["Corporate Image", "Sales", "Network", "Others"]
    cat_vals = [int(cat_counts.get(cat, 0)) for cat in cat_labels]
    max_cat = max(cat_vals) if max(cat_vals) > 0 else 1

    cat_bars = []
    for cat_name, val in zip(cat_labels, cat_vals):
      w_pct = (val / max_cat) * 100
      cat_bars.append(
          f'<div>'
          f'<div style="display:flex;justify-content:space-between;font-size:12.5px;margin-bottom:7px;">'
          f'<span style="color:#374151;font-weight:500;">{cat_name}</span>'
          f'<span style="color:#111827;font-weight:700;">{fmt_int(val)}</span>'
          f'</div>'
          f'<div style="width:100%;height:5px;background:#EEF0EF;border-radius:99px;overflow:hidden;">'
          f'<div style="width:{w_pct:.1f}%;height:5px;background:#1B3B2B;border-radius:99px;"></div>'
          f'</div>'
          f'</div>'
      )

    st.markdown(
        f'<div style="flex:1;height:100%;display:flex;flex-direction:column;justify-content:space-between;">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:14px;">'
        f'<div style="font-size:15.5px;font-weight:700;color:#111827;">Kategori berita</div>'
        f'<div style="font-size:11px;color:#6B7280;">Jumlah berita</div>'
        f'</div>'
        f'<div style="flex:1;display:flex;flex-direction:column;justify-content:space-between;padding:4px 0 6px 0;gap:14px;">'
        f'{"".join(cat_bars)}'
        f'</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

# --- KANAN: SENTIMEN PEMBERITAAN ---
with p_col2:
  with st.container(border=True, key="card_sentimen"):
    st.markdown(
        '<div style="margin-bottom:10px;">'
        '<div style="font-size:15.5px;font-weight:700;color:#111827;">Sentimen pemberitaan</div>'
        '</div>',
        unsafe_allow_html=True,
    )

    sent_html = [
        '<table class="sent-table">'
        '<thead><tr>'
        '<th style="text-align:left;">Operator</th>'
        '<th style="text-align:center;"><span style="color:#16A34A;margin-right:4px;">●</span>Positif</th>'
        '<th style="text-align:center;"><span style="color:#94A3B8;margin-right:4px;">●</span>Netral</th>'
        '<th style="text-align:center;"><span style="color:#DC2626;margin-right:4px;">●</span>Negatif</th>'
        '</tr></thead><tbody>'
    ]

    for op in OPERATOR_ORDER:
      sub_op = df_filtered[df_filtered["operator"] == op]
      tot_op = len(sub_op)
      if tot_op == 0:
        pos_s, net_s, neg_s = "—", "—", "—"
      else:
        s_col = sub_op["sentiment"].str.lower()
        c_pos = int((s_col == "positif").sum())
        c_net = int((s_col == "netral").sum())
        c_neg = int((s_col == "negatif").sum())

        pos_s = fmt_pct(c_pos, tot_op) if c_pos > 0 else "0%"
        net_s = fmt_pct(c_net, tot_op) if c_net > 0 else "—"
        neg_s = fmt_pct(c_neg, tot_op) if c_neg > 0 else "0%"

      sent_html.append(
          f'<tr>'
          f'<td style="font-weight:500;color:#1F2937;">{op}</td>'
          f'<td style="text-align:center;font-weight:600;color:#111827;">{pos_s}</td>'
          f'<td style="text-align:center;color:#9CA3AF;">{net_s}</td>'
          f'<td style="text-align:center;color:#4B5563;">{neg_s}</td>'
          f'</tr>'
      )

    sent_html.append("</tbody></table>")
    st.markdown("".join(sent_html), unsafe_allow_html=True)

    st.markdown(
        '<div style="font-size:11px;color:#9CA3AF;margin-top:10px;">— Nilai tidak tersedia pada sumber data dasbor.</div>',
        unsafe_allow_html=True,
    )

# ==============================================================================
# 6. SECTION: DAFTAR BERITA (SCROLLABLE KESELURUHAN TANPA PAGINASI)
# ==============================================================================
st.markdown("<div style='margin-top: 24px;'></div>", unsafe_allow_html=True)

t_head1, t_head2 = st.columns([3.5, 1.0])
with t_head1:
  st.markdown(
      '<div>'
      '<div style="font-size:18px;font-weight:700;color:#111827;line-height:1.25;">Daftar berita</div>'
      '<div style="font-size:12px;color:#6B7280;margin-top:2px;margin-bottom:10px;">Rincian pemberitaan sesuai pilihan region, periode, dan operator.</div>'
      '</div>',
      unsafe_allow_html=True,
  )
with t_head2:
  if not df_filtered.empty:
    export_cols = [
        c for c in ["no", "judul berita", "operator", "link berita", "tanggal", "wilayah", "kategori berita", "sentiment"]
        if c in df_filtered.columns
    ]
    excel_data = convert_df_to_excel(df_filtered[export_cols])
    st.download_button(
        label="↓ Unduh Excel (.xlsx)",
        data=excel_data,
        file_name=f"daftar_berita_area4_{datetime.now().strftime('%Y%m%d')}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
    )

with st.container(border=True, key="card_tabel"):
  if not df_filtered.empty:
    df_display = df_filtered.copy()
    if "tanggal" in df_display.columns:
      df_display = df_display.sort_values(by="tanggal", ascending=False)
    df_display = df_display.reset_index(drop=True)

    total_rows = len(df_display)
    table_rows = []
    for idx, row in df_display.iterrows():
      no_urut = idx + 1
      judul = escape_html(row.get("judul berita", "-"))
      link = str(row.get("link berita", "")).strip()
      op = str(row.get("operator", "Lainnya")).strip()
      pill_bg, pill_fg = OPERATOR_PILL_STYLES.get(op, ("#F1F5F9", "#475569"))
      domain = escape_html(extract_domain(link))
      tgl_str = fmt_indo_date(row.get("tanggal"))
      wil_str = escape_html(row.get("wilayah", "-"))
      kat_str = escape_html(row.get("kategori berita", "-"))

      judul_cell = (
          f'<a class="news-link" href="{escape_html(link)}" target="_blank" rel="noopener" title="{judul}">{judul}</a>'
          if link.startswith("http")
          else f'<span title="{judul}">{judul}</span>'
      )
      source_cell = (
          f'<a class="source-link" href="{escape_html(link)}" target="_blank" rel="noopener" title="{domain}">{domain} ↗</a>'
          if link.startswith("http")
          else domain
      )

      table_rows.append(
          f'<tr class="data-row">'
          f'<td style="color:#9CA3AF;">{no_urut}</td>'
          f'<td>{judul_cell}</td>'
          f'<td><span style="background:{pill_bg};color:{pill_fg};font-size:11px;font-weight:600;padding:3px 9px;border-radius:6px;display:inline-block;">{escape_html(op)}</span></td>'
          f'<td>{source_cell}</td>'
          f'<td style="color:#4B5563;">{tgl_str}</td>'
          f'<td style="color:#4B5563;">{wil_str}</td>'
          f'<td style="color:#4B5563;">{kat_str}</td>'
          f'</tr>'
      )

    st.markdown(
        f'<div class="news-table-wrap"><table class="news-table">'
        f'<colgroup>'
        f'<col style="width:52px;">'
        f'<col style="width:39%;">'
        f'<col style="width:100px;">'
        f'<col style="width:19%;">'
        f'<col style="width:108px;">'
        f'<col style="width:98px;">'
        f'<col style="width:130px;">'
        f'</colgroup>'
        f'<thead><tr>'
        f'<th>No.</th><th>Judul berita</th><th>Operator</th><th>Sumber berita</th><th>Tanggal</th><th>Region</th><th>Kategori berita</th>'
        f'</tr></thead>'
        f'<tbody>{"".join(table_rows)}</tbody>'
        f'</table></div>',
        unsafe_allow_html=True,
    )

    st.markdown(
        f'<div style="display:flex;justify-content:space-between;align-items:center;font-size:11.5px;color:#6B7280;margin-top:12px;">'
        f'<span>Menampilkan seluruh {fmt_int(total_rows)} berita sesuai filter</span>'
        f'<span style="color:#9CA3AF;">Gulir ke bawah di dalam tabel untuk melihat semua baris</span>'
        f'</div>',
        unsafe_allow_html=True,
    )
  else:
    st.info("Tidak ada data berita yang cocok dengan filter yang dipilih.")

# ==============================================================================
# 7. SECTION: ANALISIS & STRATEGI MINGGUAN (GRAFIK DINAMIS BERDASARKAN PERIODE NAVBAR)
# ==============================================================================
st.markdown("<div style='margin-top: 28px;'></div>", unsafe_allow_html=True)

col_an_title, col_an_meta = st.columns([3.0, 1.3])
with col_an_title:
  st.markdown(
      '<div>'
      '<div class="sec-block-title">Analisis &amp; strategi mingguan</div>'
      '<div class="sec-block-sub" style="margin-bottom:12px;">Dinamika pemberitaan, sebaran judul per operator, dan prioritas penguatan kategori.</div>'
      '</div>',
      unsafe_allow_html=True,
  )
with col_an_meta:
  st.markdown(
      f'<div style="text-align:right;padding-top:2px;">'
      f'<span style="background:#E8EFEA;border:1px solid #D5E2DA;color:#1B3B2B;font-size:11px;'
      f'font-weight:600;padding:4px 10px;border-radius:999px;display:inline-flex;align-items:center;gap:5px;">'
      f'<span>📅</span><span>{escape_html(weekly_analysis["periode"])}</span></span>'
      f'<div style="font-size:10.5px;color:#9CA3AF;margin-top:4px;">'
      f'Diperbarui: {escape_html(weekly_analysis["updated_at"])}</div>'
      f'</div>',
      unsafe_allow_html=True,
  )

# Basis data grafik diagnostik: dinamis mengikuti PERIODE navbar saja (semua region & operator)
df_diag = pd.DataFrame()
diag_start, diag_end = selected_start, selected_end
if "tanggal" in df_date_only.columns and df_date_only["tanggal"].notna().any():
  df_diag = df_date_only[df_date_only["tanggal"].notna()].copy()
  df_diag["tgl_day"] = df_diag["tanggal"].dt.normalize()
  if diag_start is None or diag_end is None:
    diag_start = df_diag["tgl_day"].min()
    diag_end = df_diag["tgl_day"].max()

with st.container(border=True, key="card_diag_1"):
  st.markdown(
      f'<div style="font-size:15.5px;font-weight:700;color:#111827;">Tren pemberitaan harian</div>'
      f'<div style="font-size:11.5px;color:#6B7280;margin-top:2px;margin-bottom:6px;">'
      f'Deteksi pola PR blast serentak vs. rilis organik harian di seluruh Area 4 · {escape_html(periode_ringkasan_text)}</div>',
      unsafe_allow_html=True,
  )
  if not df_diag.empty and diag_start is not None and diag_end is not None:
    date_axis = pd.date_range(diag_start, diag_end, freq="D")
    num_days = len(date_axis)
    show_point_labels = num_days <= 14
    cross_year = diag_start.year != diag_end.year
    x_labels = [
        f"{d.day:02d} {BULAN_ID[d.month - 1]}"
        + (f" '{str(d.year)[2:]}" if cross_year else "")
        for d in date_axis
    ]

    fig_trend = go.Figure()
    for op_name in OPERATOR_ORDER:
      sub_op = df_diag[df_diag["operator"] == op_name]
      counts_by_day = sub_op.groupby("tgl_day").size()
      y_vals = [int(counts_by_day.get(d, 0)) for d in date_axis]
      op_hex = OPERATOR_COLORS[op_name.lower()]

      scatter_kwargs = dict(
          x=x_labels,
          y=y_vals,
          name=op_name,
          line=dict(
              color=op_hex,
              width=2.8 if op_name == "Telkomsel" else 2.0,
          ),
          marker=dict(size=7 if show_point_labels else 5),
          hovertemplate=f"<b>{op_name}</b>: %{{y}} berita<extra></extra>",
      )
      if show_point_labels:
        scatter_kwargs.update(
            mode="lines+markers+text",
            text=[str(v) if v > 0 else "" for v in y_vals],
            textposition="top center",
            textfont=dict(
                size=10,
                color="#A16207" if op_name == "Indosat" else op_hex,
                family="Inter",
            ),
        )
      else:
        scatter_kwargs["mode"] = "lines+markers"

      fig_trend.add_trace(go.Scatter(**scatter_kwargs))

    xaxis_cfg = dict(
        showgrid=False,
        tickfont=dict(size=11 if num_days <= 14 else 10, color="#4B5563"),
    )
    if num_days > 14:
      xaxis_cfg["nticks"] = 15
    if num_days > 20:
      xaxis_cfg["tickangle"] = -25

    fig_trend.update_layout(
        height=230,
        margin=dict(t=32, b=16 if num_days > 20 else 8, l=12, r=12),
        font=dict(family="Inter", color="#374151"),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.05,
            x=0,
            font=dict(size=11, family="Inter"),
        ),
        xaxis=xaxis_cfg,
        yaxis=dict(
            showgrid=True,
            gridcolor="#F3F4F6",
            tickfont=dict(size=10.5, color="#6B7280"),
            rangemode="tozero",
        ),
        hovermode="x unified",
        hoverlabel=dict(
            bgcolor="#111827",
            font_size=11.5,
            font_family="Inter",
            font_color="#FFFFFF",
        ),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    st.plotly_chart(
        fig_trend,
        use_container_width=True,
        key="chart_diag_trend",
        config={"displayModeBar": False},
    )
  else:
    st.info("Data pemberitaan pada periode yang dipilih belum tersedia.")

st.markdown("<div style='margin-top: 16px;'></div>", unsafe_allow_html=True)

d2, _ = st.columns(2)

with d2:
  with st.container(border=True, key="card_diag_2"):
    st.markdown(
        f'<div style="font-size:15.5px;font-weight:700;color:#111827;">Battleground kategori (Target 70%)</div>'
        f'<div style="font-size:11.5px;color:#6B7280;margin-top:2px;margin-bottom:4px;">'
        f'Pangsa operator per topik terhadap garis batas 70% · {escape_html(periode_ringkasan_text)}</div>',
        unsafe_allow_html=True,
    )
    if not df_diag.empty:
      cat_order = ["Others", "Network", "Sales", "Corporate Image"]
      fig_battle = go.Figure()
      for op_name in OPERATOR_ORDER:
        pcts = []
        raw_cnts = []
        for c_name in cat_order:
          c_sub = df_diag[df_diag["kategori berita"] == c_name]
          tot_c = len(c_sub)
          cnt_op = len(c_sub[c_sub["operator"] == op_name])
          pct_op = (cnt_op / tot_c * 100.0) if tot_c > 0 else 0.0
          pcts.append(round(pct_op, 1))
          raw_cnts.append(cnt_op)
        fig_battle.add_trace(
            go.Bar(
                y=cat_order,
                x=pcts,
                name=op_name,
                orientation="h",
                width=0.62,
                marker=dict(
                    color=OPERATOR_COLORS[op_name.lower()],
                    line=dict(color="#FFFFFF", width=1.2),
                ),
                text=[f"{p:.0f}%" if p >= 10 else "" for p in pcts],
                textposition="inside",
                insidetextanchor="middle",
                constraintext="none",
                textfont=dict(
                    size=9.5,
                    color="#111827" if op_name == "Indosat" else "#FFFFFF",
                    weight="bold",
                    family="Inter",
                ),
                customdata=raw_cnts,
                hovertemplate=(
                    f"<b>{op_name}</b><br>%{{y}}: %{{x:.1f}}% (%{{customdata}}"
                    " berita)<extra></extra>"
                ),
            )
        )
      fig_battle.add_vline(
          x=70, line_width=2, line_dash="dash", line_color="#1B3B2B"
      )
      fig_battle.add_annotation(
          x=70,
          y=1.12,
          yref="paper",
          text="Target 70%",
          showarrow=False,
          font=dict(size=10, color="#1B3B2B", weight="bold", family="Inter"),
      )
      fig_battle.update_layout(
          barmode="stack",
          height=210,
          margin=dict(t=28, b=6, l=8, r=12),
          showlegend=False,
          font=dict(family="Inter"),
          xaxis=dict(
              range=[0, 100],
              ticksuffix="%",
              showgrid=True,
              gridcolor="#F3F4F6",
              tickfont=dict(size=10, color="#6B7280"),
          ),
          yaxis=dict(tickfont=dict(size=11, color="#374151")),
          hoverlabel=dict(
              bgcolor="#111827",
              font_size=11.5,
              font_family="Inter",
              font_color="#FFFFFF",
          ),
          paper_bgcolor="rgba(0,0,0,0)",
          plot_bgcolor="rgba(0,0,0,0)",
      )
      st.plotly_chart(
          fig_battle,
          use_container_width=True,
          key="chart_diag_battle",
          config={"displayModeBar": False},
      )
    else:
      st.info("Data kategori pada periode yang dipilih belum tersedia.")

st.markdown("<div style='margin-top: 16px;'></div>", unsafe_allow_html=True)

a1, a2 = st.columns(2)

with a1:
  with st.container(border=True, key="card_analisis_p1"):
    st.markdown(
        f'<div>'
        f'<div style="font-size:15.5px;font-weight:700;color:#111827;margin-bottom:10px;">'
        f'1. Overview Sebaran Judul Berita</div>'
        f'<div class="an-headline-box">{escape_html(weekly_analysis["p1_headline"])}</div>'
        f'{render_bullets_html(weekly_analysis["p1_bullets"])}'
        f'</div>',
        unsafe_allow_html=True,
    )

with a2:
  with st.container(border=True, key="card_analisis_p2"):
    st.markdown(
        f'<div>'
        f'<div style="font-size:15.5px;font-weight:700;color:#111827;margin-bottom:10px;">'
        f'2. Fokus Dorong Kategori Berdasarkan Celah Kompetitor</div>'
        f'<div class="an-headline-box strategy">{escape_html(weekly_analysis["p2_headline"])}</div>'
        f'{render_bullets_html(weekly_analysis["p2_bullets"])}'
        f'</div>',
        unsafe_allow_html=True,
    )

# ==============================================================================
# 8. FOOTER BAWAH HALAMAN
# ==============================================================================
st.markdown(
    '<div style="border-top:1px solid #E5E7EB;margin-top:28px;padding-top:14px;display:flex;justify-content:space-between;font-size:11px;color:#9CA3AF;">'
    '<span>Telkomsel / Media Intelligence</span>'
    '<span>Area 4 · Sulawesi, Kalimantan, Papua &amp; Maluku</span>'
    '</div>',
    unsafe_allow_html=True,
)