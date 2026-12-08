import contextlib
import html
import io
import math
import re
import uuid
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# Konfigurasi Halaman (Wide Layout)
st.set_page_config(
    page_title="Pamasuka · Media Monitoring", page_icon="📊", layout="wide"
)

# --- KONSTANTA WARNA OPERATOR & TEKS PERSENTASE ---
OPERATOR_COLORS = {
    "telkomsel": "#dc2626",  # Merah
    "xlsmart": "#1E3A8A",  # Biru tua
    "xl": "#1E3A8A",  # Biru tua
    "indosat": "#f97316",  # Orange
    "lainnya": "#CBD5E1",  # Light grey
}

OPERATOR_TEXT_COLORS = {
    "telkomsel": "#FFFFFF",  # Putih
    "xlsmart": "#FFFFFF",  # Putih
    "xl": "#FFFFFF",  # Putih
    "indosat": "#FFFFFF",  # Putih
    "lainnya": "#0F172A",  # Gelap (agar kontras di atas light grey)
}


def normalize_operator(val):
  s = str(val).strip().lower()
  if "telkomsel" in s or "tsel" in s:
    return "Telkomsel"
  if "xl" in s or "smartfren" in s or "axis" in s:
    return "XLSmart"
  if "indosat" in s or "im3" in s or "tri" in s or "ioh" in s:
    return "Indosat"
  if s == "lainnya":
    return "Lainnya"
  return "Lainnya" if not s or s == "nan" else str(val).strip()


def normalize_wilayah_std(val):
  s = str(val).strip().lower()
  if "sulawesi" in s:
    return "Sulawesi"
  if "kalimantan" in s:
    return "Kalimantan"
  if "puma" in s or "papua" in s or "maluku" in s:
    return "Puma"
  return "Lainnya"


def normalize_kategori_std(val):
  s = str(val).strip().lower()
  if "corporate" in s:
    return "Corporate Image"
  if "sales" in s:
    return "Sales"
  if "network" in s:
    return "Network"
  return "Others"


def get_operator_colors(labels):
  return [
      OPERATOR_COLORS.get(str(lbl).strip().lower(), "#CBD5E1") for lbl in labels
  ]


def get_operator_text_colors(labels):
  return [
      OPERATOR_TEXT_COLORS.get(str(lbl).strip().lower(), "#0F172A")
      for lbl in labels
  ]


def get_sorted_pie_data(series_op):
  counts = series_op.value_counts()
  if counts.empty:
    labels = ["Telkomsel", "XLSmart", "Indosat", "Lainnya"]
    values = [0, 0, 0, 0]
  else:
    sorted_items = sorted(counts.items(), key=lambda x: x[1], reverse=True)
    labels = [item[0] for item in sorted_items]
    values = [int(item[1]) for item in sorted_items]
  return (
      labels,
      values,
      get_operator_colors(labels),
      get_operator_text_colors(labels),
  )


# --- FUNGSI PEMBANTU KONVERSI EXCEL (.XLSX) ---
def convert_df_to_excel(df):
  output = io.BytesIO()
  with pd.ExcelWriter(output, engine="openpyxl") as writer:
    df.to_excel(writer, index=False, sheet_name="Daftar Berita")
  processed_data = output.getvalue()
  return processed_data


# --- DEFINISI MVP: FULL-WIDTH FIXED CONTAINER (RESPONSIF MOBILE & DESKTOP) ---
@contextlib.contextmanager
def fixed_container(y=0, y_unit="px", background_color="#FFFFFF"):
  unique_id = str(uuid.uuid4()).replace("-", "")[:8]
  container_key = f"fixed_box_{unique_id}"

  y_val = f"{y}{y_unit}" if isinstance(y, (int, float)) else y

  st.markdown(
      f"""
        <style>
        /* Background halaman utama light grey */
        .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"], .main {{
            background-color: #F8FAFC !important;
        }}
        
        [data-testid="stMainBlockContainer"], .block-container {{
            padding-top: 1rem !important;
            background-color: #F8FAFC !important;
        }}

        /* Styling Full-Width Fixed Container (Filter Bar di Atas) - DESKTOP */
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
            padding: 14px max(calc((100vw - 1440px) / 2 + 32px), 32px) !important;
            border-radius: 0px 0px 12px 12px !important;
            border-bottom: 1px solid #E2E8F0 !important;
            box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05) !important;
            box-sizing: border-box !important;
        }}

        /* KHUSUS HP / MOBILE (Layar di bawah 768px): Matikan fixed agar tidak menutupi layar */
        @media (max-width: 768px) {{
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
                box-sizing: border-box !important;
            }}
        }}
        </style>
    """,
      unsafe_allow_html=True,
  )

  with st.container(key=container_key):
    yield


# --- CUSTOM CSS GLOBAL UNTUK MEMASTIKAN CARDS TETAP PUTIH ---
st.markdown(
    """
    <style>
    [data-testid="stHeader"] {
        background-color: #FFFFFF !important;
    }
    
    .main .block-container {
        max-width: 1440px;
        padding-right: 32px;
        padding-left: 32px;
        margin: 0 auto;
        overflow: visible !important;
    }

    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, Roboto, Helvetica, sans-serif;
        font-size: 14px;
        color: #1E293B;
    }

    /* Memastikan seluruh Card & Metric Box BERWARNA PUTIH SOLID */
    .st-key-card_sov_pamasuka, .st-key-card_kategori, .st-key-card_sentimen,
    .st-key-card_sul, .st-key-card_kal, .st-key-card_puma, .st-key-card_tabel,
    .st-key-card_diag_1, .st-key-card_diag_2, .st-key-card_diag_3,
    .st-key-card_analisis_p1, .st-key-card_analisis_p2,
    [class*="st-key-metric_box_"],
    [data-testid="stContainer"][data-baseweb="block"] {
        background-color: #FFFFFF !important;
        border: 1px solid #E2E8F0 !important;
        border-radius: 12px !important;
        padding: 20px !important;
        box-shadow: 0 1px 3px rgba(0, 0, 0, 0.02) !important;
    }

    .metric-title {
        font-size: 12px;
        color: #64748B;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.5px;
        margin-bottom: 6px;
    }
    .metric-value {
        font-size: 26px;
        font-weight: 700;
        color: #0F172A;
    }
    .an-headline-box {
        background-color: #F8FAFC;
        border-left: 3.5px solid #dc2626;
        padding: 10px 14px;
        border-radius: 0 8px 8px 0;
        font-size: 13.5px;
        font-weight: 600;
        color: #0F172A;
        line-height: 1.55;
        margin-bottom: 14px;
    }
    .an-headline-box.strategy {
        border-left-color: #1E3A8A;
    }
    .an-bullet-list {
        margin: 0;
        padding-left: 18px;
        color: #334155;
        font-size: 13px;
        line-height: 1.65;
    }
    .an-bullet-list li {
        margin-bottom: 8px;
    }
    </style>
""",
    unsafe_allow_html=True,
)

# --- LOAD DATA DARI GOOGLE SHEETS CSV ---
SHEET_CSV_URL = "https://docs.google.com/spreadsheets/d/e/2PACX-1vR5Y_Pk8R8CQApJ4Qx1XD5Dx7tbS5OC185PQQhji7fY6hp5PTPsV-2wMbnMqZBr5fREJFnjknLHrkGe/pub?gid=1142274170&single=true&output=csv"
ANALYSIS_CSV_URL = "https://docs.google.com/spreadsheets/d/e/2PACX-1vR5Y_Pk8R8CQApJ4Qx1XD5Dx7tbS5OC185PQQhji7fY6hp5PTPsV-2wMbnMqZBr5fREJFnjknLHrkGe/pub?gid=1049030224&single=true&output=csv"


@st.cache_data(ttl=300)
def load_data(url):
  try:
    df = pd.read_csv(url)
    df.columns = [str(c).strip().lower() for c in df.columns]
    if "tanggal" in df.columns:
      df["tanggal"] = pd.to_datetime(df["tanggal"], errors="coerce")
    if "operator" in df.columns:
      df["operator"] = df["operator"].apply(normalize_operator)
    return df
  except Exception:
    data_dummy = {
        "no": [1, 2, 3, 4, 5, 6, 7, 8],
        "judul berita": [
            "IM3 Platinum Hadirkan Jaringan Baru",
            "Gaming hingga Kreativitas didukung Telkomsel",
            "Dari Yogyakarta hingga Sulawesi",
            "Indosat 5G di Samarinda Perluas Jangkauan",
            "XLSmart Perluas Pengalaman Digital",
            "Telkomsel Siaga di Sulawesi",
            "Indosat Ekspansi Kalimantan",
            "XLSmart Jaringan Baru Puma",
        ],
        "operator": [
            "Indosat",
            "Telkomsel",
            "XLSmart",
            "Indosat",
            "XLSmart",
            "Telkomsel",
            "Indosat",
            "XLSmart",
        ],
        "link berita": [
            "https://url1.com",
            "https://url2.com",
            "https://url3.com",
            "https://url4.com",
            "https://url5.com",
            "https://url6.com",
            "https://url7.com",
            "https://url8.com",
        ],
        "tanggal": [
            "2026-12-02",
            "2026-12-03",
            "2026-12-04",
            "2026-12-05",
            "2026-12-06",
            "2026-12-07",
            "2026-12-08",
            "2026-12-08",
        ],
        "wilayah": [
            "kalimantan",
            "sulawesi",
            "kalimantan",
            "kalimantan",
            "sulawesi",
            "sulawesi",
            "kalimantan",
            "puma",
        ],
        "kategori berita": [
            "Corporate Image",
            "Sales",
            "Corporate Image",
            "Network",
            "Corporate Image",
            "Network",
            "Sales",
            "Corporate Image",
        ],
        "sentiment": [
            "Positif",
            "Positif",
            "Positif",
            "Netral",
            "Positif",
            "Positif",
            "Positif",
            "Positif",
        ],
    }
    df_dummy = pd.DataFrame(data_dummy)
    df_dummy["tanggal"] = pd.to_datetime(df_dummy["tanggal"])
    df_dummy["operator"] = df_dummy["operator"].apply(normalize_operator)
    return df_dummy


@st.cache_data(ttl=300)
def load_weekly_analysis(url):
  try:
    df_an = pd.read_csv(url)
    df_an.columns = [str(c).strip().lower() for c in df_an.columns]
    if not df_an.empty:
      row = df_an.iloc[0]
      p1_head = str(row.get("poin1_headline", "")).strip()
      p1_bul = str(row.get("poin1_bullets", "")).strip()
      p2_head = str(row.get("poin2_headline", "")).strip()
      p2_bul = str(row.get("poin2_bullets", "")).strip()
      if p1_head or p1_bul or p2_head or p2_bul:
        return {
            "periode": str(row.get("periode", "-")).strip(),
            "updated_at": str(row.get("updated_at", "-")).strip(),
            "p1_headline": p1_head,
            "p1_bullets": [b.strip() for b in p1_bul.split("\n") if b.strip()],
            "p2_headline": p2_head,
            "p2_bullets": [b.strip() for b in p2_bul.split("\n") if b.strip()],
        }
  except Exception:
    pass
  return {
      "periode": "7 Hari Terakhir",
      "updated_at": "-",
      "p1_headline": (
          "Ringkasan peta dominasi topik minggu ini belum tersedia di tab"
          " Analisis_Mingguan."
      ),
      "p1_bullets": [
          "**Status Sinkronisasi:** Jalankan fungsi"
          " generateAnalisisMingguanPamasuka di Google Apps Script untuk"
          " mengisi kolom A2:F2."
      ],
      "p2_headline": (
          "Rekomendasi taktis menuju ≥70% Share of Voice akan muncul otomatis"
          " setelah skrip dijalankan."
      ),
      "p2_bullets": [
          "**Langkah Berikutnya:** Pastikan tab Analisis_Mingguan sudah"
          " memiliki header periode, updated_at, poin1_headline,"
          " poin1_bullets, poin2_headline, dan poin2_bullets."
      ],
  }


def get_default_date_range(dataframe):
  start = pd.to_datetime("2026-12-01")
  today_wita = (
      pd.Timestamp.now(tz="Asia/Makassar").tz_localize(None).normalize()
  )
  if "tanggal" in dataframe.columns and dataframe["tanggal"].notna().any():
    max_dt = dataframe["tanggal"].max().normalize()
    end = max(start, today_wita, max_dt)
  else:
    end = max(start, today_wita)
  return [start, end]


df = load_data(SHEET_CSV_URL)
weekly_analysis = load_weekly_analysis(ANALYSIS_CSV_URL)
DEFAULT_PERIODE = get_default_date_range(df)

# --- INISIALISASI SESSION STATE & HISTORY ---
if "filter_wilayah" not in st.session_state:
  st.session_state.filter_wilayah = "Area"
if "filter_periode" not in st.session_state:
  st.session_state.filter_periode = DEFAULT_PERIODE.copy()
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


def save_current_state():
  current_snapshot = {
      "wilayah": st.session_state.filter_wilayah,
      "periode": st.session_state.filter_periode,
      "tsel": st.session_state.op_telkomsel,
      "xl": st.session_state.op_xlsmart,
      "isat": st.session_state.op_indosat,
      "lainnya": st.session_state.op_lainnya,
  }
  if (
      not st.session_state.history_state
      or st.session_state.history_state[-1] != current_snapshot
  ):
    st.session_state.history_state.append(current_snapshot)


def go_back():
  if len(st.session_state.history_state) > 1:
    st.session_state.history_state.pop()
    prev_state = st.session_state.history_state[-1]
    st.session_state.filter_wilayah = prev_state["wilayah"]
    st.session_state.filter_periode = prev_state["periode"]
    st.session_state.op_telkomsel = prev_state["tsel"]
    st.session_state.op_xlsmart = prev_state["xl"]
    st.session_state.op_indosat = prev_state["isat"]
    st.session_state.op_lainnya = prev_state["lainnya"]


def reset_filters():
  st.session_state.filter_wilayah = "Area"
  st.session_state.filter_periode = DEFAULT_PERIODE.copy()
  st.session_state.op_telkomsel = True
  st.session_state.op_xlsmart = True
  st.session_state.op_indosat = True
  st.session_state.op_lainnya = True
  st.session_state.history_state.clear()


if not st.session_state.history_state:
  save_current_state()

# =========================================================================
# 1. FILTER BAR FULL-WIDTH
# =========================================================================
with fixed_container(y=0):
  st.markdown(
      "<div style='font-size: 13px; font-weight: 600; color: #0F172A;"
      " margin-bottom: 6px;'>🔍 Filter Data Berita</div>",
      unsafe_allow_html=True,
  )
  f_col1, f_col2, f_col3, f_col4, f_col5 = st.columns(
      [2.0, 1.5, 2.6, 0.7, 0.7]
  )

  with f_col1:
    st.markdown(
        "<span style='font-size: 11px; font-weight: 600;"
        " color: #64748B;'>Wilayah</span>",
        unsafe_allow_html=True,
    )
    pilihan_wilayah = st.radio(
        "Wilayah",
        ["Area", "Sulawesi", "Kalimantan", "Puma"],
        key="filter_wilayah",
        horizontal=True,
        label_visibility="collapsed",
    )

  with f_col2:
    st.markdown(
        "<span style='font-size: 11px; font-weight: 600;"
        " color: #64748B;'>Periode</span>",
        unsafe_allow_html=True,
    )
    periode = st.date_input(
        "Periode", key="filter_periode", label_visibility="collapsed"
    )

  with f_col3:
    st.markdown(
        "<span style='font-size: 11px; font-weight: 600;"
        " color: #64748B;'>Operator</span>",
        unsafe_allow_html=True,
    )
    c_op1, c_op2, c_op3, c_op4 = st.columns(4)
    with c_op1:
      chk_tsel = st.checkbox("Telkomsel", key="op_telkomsel")
    with c_op2:
      chk_xl = st.checkbox("XLSmart", key="op_xlsmart")
    with c_op3:
      chk_isat = st.checkbox("Indosat", key="op_indosat")
    with c_op4:
      chk_other = st.checkbox("Lainnya", key="op_lainnya")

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
        "<span style='font-size: 11px; font-weight: 600; color:"
        " transparent;'>Back</span>",
        unsafe_allow_html=True,
    )
    st.button(
        "⬅️ Back",
        on_click=go_back,
        use_container_width=True,
        help="Kembali ke filter sebelumnya",
    )

  with f_col5:
    st.markdown(
        "<span style='font-size: 11px; font-weight: 600; color:"
        " transparent;'>Reset</span>",
        unsafe_allow_html=True,
    )
    st.button("🔄 Reset", on_click=reset_filters, use_container_width=True)

save_current_state()

# --- PROSES FILTERING DATA ---
df_filtered = df.copy()
if pilihan_wilayah != "Area":
  df_filtered = df_filtered[
      df_filtered["wilayah"].str.strip().str.lower() == pilihan_wilayah.lower()
  ]
df_filtered = df_filtered[df_filtered["operator"].isin(operators)]

if (
    isinstance(periode, (list, tuple))
    and len(periode) == 2
    and "tanggal" in df_filtered.columns
):
  start_date, end_date = pd.to_datetime(periode[0]), pd.to_datetime(periode[1])
  tgl_norm = df_filtered["tanggal"].dt.normalize()
  df_filtered = df_filtered[(tgl_norm >= start_date) & (tgl_norm <= end_date)]

df_pamasuka_sov = df.copy()
df_pamasuka_sov = df_pamasuka_sov[df_pamasuka_sov["operator"].isin(operators)]
if (
    isinstance(periode, (list, tuple))
    and len(periode) == 2
    and "tanggal" in df_pamasuka_sov.columns
):
  start_date, end_date = pd.to_datetime(periode[0]), pd.to_datetime(periode[1])
  tgl_norm_sov = df_pamasuka_sov["tanggal"].dt.normalize()
  df_pamasuka_sov = df_pamasuka_sov[
      (tgl_norm_sov >= start_date) & (tgl_norm_sov <= end_date)
  ]


def handle_pie_click(event_selection, region_name="Area"):
  if (
      event_selection
      and "selection" in event_selection
      and event_selection["selection"]["points"]
  ):
    point = event_selection["selection"]["points"][0]
    if "label" in point:
      clicked_op = point["label"]
      st.session_state.op_telkomsel = clicked_op == "Telkomsel"
      st.session_state.op_xlsmart = clicked_op == "XLSmart"
      st.session_state.op_indosat = clicked_op == "Indosat"
      st.session_state.op_lainnya = clicked_op == "Lainnya"
      if region_name != "Area":
        st.session_state.filter_wilayah = region_name
      save_current_state()
      st.rerun()


# --- SPACING RESPONSIF (DESKTOP VS MOBILE) ---
st.markdown(
    """
    <style>
    .content-spacer {
        margin-top: 140px;
    }
    @media (max-width: 768px) {
        .content-spacer {
            margin-top: 15px !important;
        }
    }
    </style>
    <div class='content-spacer'></div>
""",
    unsafe_allow_html=True,
)

# =========================================================================
# 2. HEADER JUDUL DASHBOARD
# =========================================================================
col_head1, col_head2 = st.columns([3, 1])
with col_head1:
  st.title("Media monitoring")
  st.markdown(
      "<p style='color: #64748B; font-size: 13px; margin-top: -10px;"
      " margin-bottom: 15px;'>Pantau pemberitaan operator dan distribusi"
      " eksposur di wilayah Pamasuka.</p>",
      unsafe_allow_html=True,
  )
with col_head2:
  st.markdown(
      "<p style='text-align: right; font-size: 12px; color: #64748B;'>Sulawesi"
      " · Kalimantan · Papua & Maluku</p>",
      unsafe_allow_html=True,
  )

# --- AREA KONTEN BAWAH ---
st.markdown("<div style='margin-top: 20px;'></div>", unsafe_allow_html=True)

col_info_title, col_info_note = st.columns([3, 1])
with col_info_title:
  st.markdown(
      "<h3 style='font-size: 20px; font-weight: 700; color: #0F172A;"
      " margin-bottom: 15px;'>Ringkasan pemberitaan</h3>",
      unsafe_allow_html=True,
  )
with col_info_note:
  st.markdown(
      "<p style='text-align: right; font-size: 11px; color: #64748B;'>Seluruh"
      " kartu & daftar berita mengikuti filter</p>",
      unsafe_allow_html=True,
  )

total_berita = len(df_filtered)
count_telkomsel = len(
    df_filtered[df_filtered["operator"].str.lower() == "telkomsel"]
)
count_xlsmart = len(
    df_filtered[df_filtered["operator"].str.lower() == "xlsmart"]
)
count_indosat = len(
    df_filtered[df_filtered["operator"].str.lower() == "indosat"]
)
count_lainnya = len(
    df_filtered[df_filtered["operator"].str.lower() == "lainnya"]
)

m1, m2, m3, m4, m5 = st.columns(5)
with m1:
  with st.container(border=True, key="metric_box_1"):
    st.markdown(
        "<div class='metric-title'>Total Berita 📄</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"<div class='metric-value'>{total_berita} <span style='font-size:"
        " 13px; font-weight: normal; color: #64748B;'>berita</span></div>",
        unsafe_allow_html=True,
    )
with m2:
  with st.container(border=True, key="metric_box_2"):
    st.markdown(
        "<div class='metric-title'><span style='color:#dc2626'>●</span>"
        " Telkomsel</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"<div class='metric-value'>{count_telkomsel} <span"
        " style='font-size: 13px; font-weight: normal; color:"
        " #64748B;'>berita</span></div>",
        unsafe_allow_html=True,
    )
with m3:
  with st.container(border=True, key="metric_box_3"):
    st.markdown(
        "<div class='metric-title'><span style='color:#1E3A8A'>●</span>"
        " XLSmart</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"<div class='metric-value'>{count_xlsmart} <span"
        " style='font-size: 13px; font-weight: normal; color:"
        " #64748B;'>berita</span></div>",
        unsafe_allow_html=True,
    )
with m4:
  with st.container(border=True, key="metric_box_4"):
    st.markdown(
        "<div class='metric-title'><span style='color:#f97316'>●</span>"
        " Indosat</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"<div class='metric-value'>{count_indosat} <span"
        " style='font-size: 13px; font-weight: normal; color:"
        " #64748B;'>berita</span></div>",
        unsafe_allow_html=True,
    )
with m5:
  with st.container(border=True, key="metric_box_5"):
    st.markdown(
        "<div class='metric-title'><span style='color:#CBD5E1'>●</span>"
        " Lainnya</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"<div class='metric-value'>{count_lainnya} <span"
        " style='font-size: 13px; font-weight: normal; color:"
        " #64748B;'>berita</span></div>",
        unsafe_allow_html=True,
    )

st.markdown("<div style='margin-top: 25px;'></div>", unsafe_allow_html=True)

# --- BAGIAN GRAFIK UTAMA ---
c1, c2, c3 = st.columns([1.2, 1.2, 1.3])

with c1:
  with st.container(border=True, key="card_sov_pamasuka"):
    col_t1, col_t2 = st.columns([3, 1])
    with col_t1:
      st.markdown(
          "<div style='font-size: 15px; font-weight: 600; color:"
          " #0F172A;'>Operator SOV Pamasuka</div>",
          unsafe_allow_html=True,
      )
    with col_t2:
      st.markdown(
          "<div style='text-align: right;'><span style='background: #E2E8F0;"
          " padding: 2px 6px; border-radius: 4px; font-size: 10px; font-weight:"
          " 600; color: #475569;'>FILTER</span></div>",
          unsafe_allow_html=True,
      )
    st.markdown(
        "<div style='font-size: 11px; color: #64748B; margin-bottom:"
        " 5px;'>Mengikuti filter operator & tanggal</div>",
        unsafe_allow_html=True,
    )

    labels_sov, values_sov, colors_sov, text_colors_sov = get_sorted_pie_data(
        df_pamasuka_sov["operator"]
    )
    total_pamasuka_sov = len(df_pamasuka_sov)

    fig_sov = go.Figure(
        data=[
            go.Pie(
                labels=labels_sov,
                values=values_sov,
                hole=0.65,
                domain=dict(x=[0, 0.65]),
                marker_colors=colors_sov,
                insidetextfont=dict(color=text_colors_sov),
                marker=dict(line=dict(color="#ffffff", width=2)),
                pull=[0.03] * len(labels_sov),
                sort=False,
                direction="clockwise",
                rotation=0,
            )
        ]
    )
    fig_sov.update_layout(
        showlegend=True,
        legend=dict(orientation="v", x=0.72, y=0.5, font=dict(size=11)),
        margin=dict(t=0, b=0, l=0, r=0),
        height=200,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        annotations=[
            dict(
                text=(
                    f"<b>{total_pamasuka_sov}</b><br><span"
                    " style='font-size:10px; color:#64748b;'>Total"
                    " Berita</span>"
                ),
                x=0.325,
                y=0.5,
                xanchor="center",
                yanchor="middle",
                showarrow=False,
                font_size=16,
            )
        ],
    )
    selected_sov = st.plotly_chart(
        fig_sov,
        use_container_width=True,
        key="chart_sov_pamasuka",
        on_select="rerun",
        selection_mode="points",
    )
    handle_pie_click(selected_sov, region_name="Area")
    st.markdown(
        "<div style='font-size: 11px; color: #64748B; margin-top: 5px;'>🔒"
        " Kebal terhadap filter wilayah.</div>",
        unsafe_allow_html=True,
    )

with c2:
  with st.container(border=True, key="card_kategori"):
    st.markdown(
        "<div style='font-size: 15px; font-weight: 600; color:"
        " #0F172A;'>Kategori berita</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        "<div style='font-size: 11px; color: #64748B; margin-bottom: 2px;'>Jumlah"
        " pemberitaan per kategori</div>",
        unsafe_allow_html=True,
    )

    cat_counts = df_filtered["kategori berita"].value_counts()
    cat_labels = ["Corporate Image", "Sales", "Network", "Others"]
    y_cat = [cat_counts.get(cat, 0) for cat in cat_labels]
    max_y = max(y_cat) if max(y_cat) > 0 else 10

    fig_cat = px.bar(
        x=cat_labels,
        y=y_cat,
        text=y_cat,
        color_discrete_sequence=["#1E3A8A"],
    )
    fig_cat.update_traces(
        textposition="outside",
        textfont=dict(size=12, color="#0F172A", weight="bold"),
        cliponaxis=False,
    )
    fig_cat.update_layout(
        xaxis_title="",
        yaxis_title="",
        yaxis=dict(range=[0, max_y * 1.2], showgrid=True, gridcolor="#F1F5F9"),
        margin=dict(t=25, b=0, l=0, r=0),
        height=265,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    st.plotly_chart(fig_cat, use_container_width=True, key="chart_kategori")

with c3:
  with st.container(border=True, key="card_sentimen"):
    st.markdown(
        "<div style='font-size: 15px; font-weight: 600; color:"
        " #0F172A;'>Sentimen pemberitaan</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        "<div style='font-size: 11px; color: #64748B; margin-bottom:"
        " 12px;'>Proporsi positif dan negatif per operator</div>",
        unsafe_allow_html=True,
    )

    st.markdown(
        """
            <div style='display: flex; justify-content: space-between; font-size: 11px; margin-bottom: 8px;'>
                <div><span style='color: #16a34a;'>●</span> Positif &nbsp;&nbsp; <span style='color: #d97706;'>●</span> Negatif</div>
                <div style='color: #64748B;'>Negatif</div>
            </div>
        """,
        unsafe_allow_html=True,
    )

    sentiments = [
        {"op": "Telkomsel", "pos": 99.3, "neg": "0,7%"},
        {"op": "XLSmart", "pos": 100.0, "neg": "0%"},
        {"op": "Indosat", "pos": 99.53, "neg": "0,47%"},
        {"op": "Lainnya", "pos": 100.0, "neg": "0%"},
    ]

    for s in sentiments:
      st.markdown(
          f"""
                <div style='font-size: 12px; margin-bottom: 2px; display: flex; justify-content: space-between;'>
                    <b>{s['op']}</b>
                    <span style='color: #16a34a; font-weight: 600;'>{s['pos']}%</span>
                </div>
                <div style='display: flex; align-items: center; gap: 10px; margin-bottom: 10px;'>
                    <div style='background: #E2E8F0; border-radius: 4px; height: 8px; flex-grow: 1;'>
                        <div style='background: #16a34a; width: {s['pos']}%; height: 8px; border-radius: 4px;'></div>
                    </div>
                    <span style='font-size: 11px; color: #64748B; width: 35px; text-align: right;'>{s['neg']}</span>
                </div>
            """,
          unsafe_allow_html=True,
      )
    st.markdown(
        "<div style='font-size: 10px; color: #64748B; text-align: right;"
        " margin-top: -5px;'>Porsi negatif ditulis terpisah agar tetap"
        " terbaca.</div>",
        unsafe_allow_html=True,
    )

st.markdown("<div style='margin-top: 25px;'></div>", unsafe_allow_html=True)

# --- SHARE OF VOICE PER WILAYAH ---
col_sov_w1, col_sov_w2 = st.columns([3, 1])
with col_sov_w1:
  st.markdown(
      "<h3 style='font-size: 20px; font-weight: 700; color: #0F172A;"
      " margin-bottom: 15px;'>Share of voice per wilayah</h3>",
      unsafe_allow_html=True,
  )
with col_sov_w2:
  st.markdown(
      "<p style='text-align: right; font-size: 11px; color: #64748B;'>Persentase"
      " dibulatkan sesuai snapshot · — tidak berlabel pada referensi</p>",
      unsafe_allow_html=True,
  )

w1, w2, w3 = st.columns(3)


def render_regional_pie_dynamic(wilayah_name, key_name):
  df_reg = df_filtered[
      df_filtered["wilayah"].str.strip().str.lower() == wilayah_name.lower()
  ]
  total_reg = len(df_reg)
  labels, values, colors, text_colors = get_sorted_pie_data(df_reg["operator"])

  fig = go.Figure(
      data=[
          go.Pie(
              labels=labels,
              values=values,
              hole=0.65,
              domain=dict(x=[0, 0.65]),
              marker_colors=colors,
              insidetextfont=dict(color=text_colors),
              marker=dict(line=dict(color="#ffffff", width=2)),
              pull=[0.03] * len(labels),
              sort=False,
              direction="clockwise",
              rotation=0,
          )
      ]
  )
  fig.update_layout(
      showlegend=True,
      legend=dict(orientation="v", x=0.72, y=0.5, font=dict(size=11)),
      margin=dict(t=10, b=10, l=10, r=10),
      height=180,
      paper_bgcolor="rgba(0,0,0,0)",
      plot_bgcolor="rgba(0,0,0,0)",
      annotations=[
          dict(
              text=(
                  f"<b>{total_reg}</b><br><span style='font-size:9px;"
                  " color:#64748b;'>Total Berita</span>"
              ),
              x=0.325,
              y=0.5,
              xanchor="center",
              yanchor="middle",
              showarrow=False,
              font_size=14,
          )
      ],
  )
  sel_chart = st.plotly_chart(
      fig,
      use_container_width=True,
      key=key_name,
      on_select="rerun",
      selection_mode="points",
  )
  handle_pie_click(sel_chart, region_name=wilayah_name.capitalize())


with w1:
  with st.container(border=True, key="card_sul"):
    st.markdown(
        "<div style='font-size: 15px; font-weight: 600; color:"
        " #0F172A;'>Operator SOV Sulawesi</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        "<div style='font-size: 11px; color: #64748B; margin-bottom:"
        " 8px;'>Distribusi pemberitaan per operator</div>",
        unsafe_allow_html=True,
    )
    render_regional_pie_dynamic("sulawesi", "chart_sulawesi")

with w2:
  with st.container(border=True, key="card_kal"):
    st.markdown(
        "<div style='font-size: 15px; font-weight: 600; color:"
        " #0F172A;'>Operator SOV Kalimantan</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        "<div style='font-size: 11px; color: #64748B; margin-bottom:"
        " 8px;'>Distribusi pemberitaan per operator</div>",
        unsafe_allow_html=True,
    )
    render_regional_pie_dynamic("kalimantan", "chart_kalimantan")

with w3:
  with st.container(border=True, key="card_puma"):
    st.markdown(
        "<div style='font-size: 15px; font-weight: 600; color:"
        " #0F172A;'>Operator SOV Puma</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        "<div style='font-size: 11px; color: #64748B; margin-bottom:"
        " 8px;'>Papua & Maluku</div>",
        unsafe_allow_html=True,
    )
    render_regional_pie_dynamic("puma", "chart_puma")

st.markdown("<div style='margin-top: 25px;'></div>", unsafe_allow_html=True)

# --- TABEL DAFTAR BERITA & TOMBOL DOWNLOAD EXCEL (.XLSX) ---
col_tabel_title, col_tabel_btn = st.columns([2.3, 1.7])
with col_tabel_title:
  st.markdown(
      "<h3 style='font-size: 20px; font-weight: 700; color: #0F172A;"
      " margin-bottom: 2px;'>Daftar berita</h3>",
      unsafe_allow_html=True,
  )
  st.markdown(
      "<p style='font-size: 12px; color: #64748B; margin-bottom: 10px;'>Rincian"
      " pemberitaan sesuai pilihan wilayah, periode, dan operator.</p>",
      unsafe_allow_html=True,
  )

with col_tabel_btn:
  if not df_filtered.empty:
    excel_data = convert_df_to_excel(df_filtered)
    st.download_button(
        label="📊 Download Excel (.xlsx)",
        data=excel_data,
        file_name="daftar_berita_pamasuka.xlsx",
        mime=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        use_container_width=True,
    )

with st.container(border=True, key="card_tabel"):
  if not df_filtered.empty:
    st.dataframe(df_filtered, use_container_width=True, hide_index=True)
    col_foot1, col_foot2 = st.columns([1, 1])
    with col_foot1:
      st.markdown(
          f"<p style='font-size: 11px; color: #64748B; margin: 0;'>{len(df_filtered)}"
          " baris ditampilkan dari snapshot</p>",
          unsafe_allow_html=True,
      )
    with col_foot2:
      st.markdown(
          "<p style='text-align: right; font-size: 11px; color: #64748B;"
          " margin: 0;'>Judul dan tautan dipertahankan terpotong sesuai"
          " referensi.</p>",
          unsafe_allow_html=True,
      )
  else:
    st.info("Tidak ada data berita yang cocok dengan filter yang dipilih.")

# =========================================================================
# 3. ANALISIS & STRATEGI MINGGUAN (3 GRAFIK DIAGNOSTIK + 2 KARTU AI)
# =========================================================================
st.markdown("<div style='margin-top: 28px;'></div>", unsafe_allow_html=True)

col_an_title, col_an_meta = st.columns([3, 1.3])
with col_an_title:
  st.markdown(
      "<h3 style='font-size: 20px; font-weight: 700; color: #0F172A;"
      " margin-bottom: 2px;'>Analisis &amp; Strategi Mingguan</h3>",
      unsafe_allow_html=True,
  )
  st.markdown(
      "<p style='font-size: 12px; color: #64748B; margin-bottom: 12px;'>Diagnostik"
      " 7 hari terakhir (sinkron dengan data AI) &amp; rekomendasi taktis menuju"
      " ≥70% Share of Voice.</p>",
      unsafe_allow_html=True,
  )
with col_an_meta:
  st.markdown(
      f"<div style='text-align: right; padding-top: 6px;'>"
      f"<span style='background: #E2E8F0; color: #334155; font-size: 11px;"
      f" font-weight: 600; padding: 4px 10px; border-radius: 6px;'>"
      f"📅 {html.escape(weekly_analysis['periode'])}</span>"
      f"<div style='font-size: 10.5px; color: #94A3B8; margin-top: 4px;'>"
      f"Diperbarui: {html.escape(weekly_analysis['updated_at'])}</div>"
      f"</div>",
      unsafe_allow_html=True,
  )

# Siapkan irisan tepat 7 hari terakhir dari df utama (identik dengan AnalisisMingguan.gs)
df_7d = pd.DataFrame()
if "tanggal" in df.columns and df["tanggal"].notna().any():
  df_valid_dt = df[df["tanggal"].notna()].copy()
  df_valid_dt["tgl_day"] = df_valid_dt["tanggal"].dt.normalize()
  latest_7d = df_valid_dt["tgl_day"].max()
  start_7d = latest_7d - pd.Timedelta(days=6)
  df_7d = df_valid_dt[
      (df_valid_dt["tgl_day"] >= start_7d) & (df_valid_dt["tgl_day"] <= latest_7d)
  ].copy()
  df_7d["wilayah_std"] = df_7d["wilayah"].apply(normalize_wilayah_std)
  df_7d["kategori_std"] = df_7d["kategori berita"].apply(normalize_kategori_std)

# --- BARIS 1 GRAFIK: TREN HARIAN 7 HARI TERAKHIR (100% WIDTH CONTAINER) ---
with st.container(border=True, key="card_diag_1"):
  st.markdown(
      "<div style='font-size: 15px; font-weight: 600; color: #0F172A;'>Tren"
      " Harian 7 Hari Terakhir</div>",
      unsafe_allow_html=True,
  )
  st.markdown(
      "<div style='font-size: 11px; color: #64748B; margin-bottom: 6px;'>Deteksi"
      " pola PR blast serentak vs. rilis organik harian di seluruh Area 4</div>",
      unsafe_allow_html=True,
  )
  if not df_7d.empty:
    date_axis = pd.date_range(start_7d, latest_7d, freq="D")
    x_labels = [d.strftime("%d %b") for d in date_axis]
    fig_trend = go.Figure()
    for op_name in ["Telkomsel", "XLSmart", "Indosat", "Lainnya"]:
      sub_op = df_7d[df_7d["operator"] == op_name]
      counts_by_day = sub_op.groupby("tgl_day").size()
      y_vals = [int(counts_by_day.get(d, 0)) for d in date_axis]
      fig_trend.add_trace(
          go.Scatter(
              x=x_labels,
              y=y_vals,
              name=op_name,
              mode="lines+markers+text",
              text=[str(v) if v > 0 else "" for v in y_vals],
              textposition="top center",
              textfont=dict(size=10, color=OPERATOR_COLORS[op_name.lower()]),
              line=dict(
                  color=OPERATOR_COLORS[op_name.lower()],
                  width=2.8 if op_name == "Telkomsel" else 2.0,
              ),
              marker=dict(size=7),
          )
      )
    fig_trend.update_layout(
        height=230,
        margin=dict(t=32, b=8, l=12, r=12),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.04,
            x=0,
            font=dict(size=11),
        ),
        xaxis=dict(showgrid=False, tickfont=dict(size=11)),
        yaxis=dict(
            showgrid=True,
            gridcolor="#F1F5F9",
            tickfont=dict(size=10.5),
            rangemode="tozero",
        ),
        hovermode="x unified",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    st.plotly_chart(fig_trend, use_container_width=True, key="chart_diag_trend")
  else:
    st.info("Data 7 hari terakhir belum tersedia.")

st.markdown("<div style='margin-top: 16px;'></div>", unsafe_allow_html=True)

# --- BARIS 2 GRAFIK: BATTLEGROUND KATEGORI & SURPLUS/DEFISIT (50 / 50) ---
d2, d3 = st.columns(2)

with d2:
  with st.container(border=True, key="card_diag_2"):
    st.markdown(
        "<div style='font-size: 15px; font-weight: 600;"
        " color: #0F172A;'>Battleground Kategori (Target 70%)</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        "<div style='font-size: 11px; color: #64748B; margin-bottom: 6px;'>Pangsa"
        " operator per topik terhadap garis batas 70%</div>",
        unsafe_allow_html=True,
    )
    if not df_7d.empty:
      cat_order = ["Others", "Network", "Sales", "Corporate Image"]
      fig_battle = go.Figure()
      for op_name in ["Telkomsel", "XLSmart", "Indosat", "Lainnya"]:
        pcts = []
        raw_cnts = []
        for c_name in cat_order:
          c_sub = df_7d[df_7d["kategori_std"] == c_name]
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
                marker_color=OPERATOR_COLORS[op_name.lower()],
                text=[f"{p:.0f}%" if p >= 10 else "" for p in pcts],
                textposition="inside",
                insidetextanchor="middle",
                textfont=dict(
                    size=10.5,
                    color=OPERATOR_TEXT_COLORS[op_name.lower()],
                    weight="bold",
                ),
                customdata=raw_cnts,
                hovertemplate=(
                    f"<b>{op_name}</b><br>%{{y}}: %{{x:.1f}}% (%{{customdata}}"
                    " berita)<extra></extra>"
                ),
            )
        )
      fig_battle.add_vline(
          x=70, line_width=2, line_dash="dash", line_color="#0F172A"
      )
      fig_battle.add_annotation(
          x=70,
          y=1.08,
          yref="paper",
          text="Target 70%",
          showarrow=False,
          font=dict(size=10.5, color="#0F172A", weight="bold"),
      )
      fig_battle.update_layout(
          barmode="stack",
          height=268,
          margin=dict(t=28, b=8, l=8, r=8),
          showlegend=False,
          xaxis=dict(
              range=[0, 100],
              ticksuffix="%",
              showgrid=True,
              gridcolor="#F1F5F9",
              tickfont=dict(size=10),
          ),
          yaxis=dict(tickfont=dict(size=11)),
          paper_bgcolor="rgba(0,0,0,0)",
          plot_bgcolor="rgba(0,0,0,0)",
      )
      st.plotly_chart(
          fig_battle, use_container_width=True, key="chart_diag_battle"
      )
    else:
      st.info("Data kategori 7 hari belum tersedia.")

with d3:
  with st.container(border=True, key="card_diag_3"):
    st.markdown(
        "<div style='font-size: 15px; font-weight: 600; color: #0F172A;'>Surplus"
        " / Defisit Kuota 70%</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        "<div style='font-size: 11px; color: #64748B; margin-bottom: 4px;'>Posisi"
        " agregat Area 4 vs. selisih kuota berita per sub-wilayah</div>",
        unsafe_allow_html=True,
    )
    if not df_7d.empty:
      # 1. GRAFIK ATAS: TOTAL AREA 4 (2 ELEMEN: TELKOMSEL VS KOMPETITOR + GARIS 70%)
      tot_area = len(df_7d)
      tsel_area = len(df_7d[df_7d["operator"] == "Telkomsel"])
      comp_area = tot_area - tsel_area
      tsel_area_pct = (tsel_area / tot_area * 100.0) if tot_area > 0 else 0.0
      comp_area_pct = (comp_area / tot_area * 100.0) if tot_area > 0 else 0.0
      needed_area = math.ceil((0.7 / 0.3) * comp_area)
      delta_area = tsel_area - needed_area
      delta_area_lbl = (
          f"Surplus +{delta_area}" if delta_area >= 0 else f"Defisit {delta_area}"
      )

      fig_area4 = go.Figure()
      fig_area4.add_trace(
          go.Bar(
              y=["Total Area 4"],
              x=[round(tsel_area_pct, 1)],
              name="Telkomsel",
              orientation="h",
              marker_color="#dc2626",
              text=[
                  f"Telkomsel {tsel_area_pct:.1f}% ({tsel_area})"
                  if tsel_area_pct >= 25
                  else f"{tsel_area_pct:.0f}%"
              ],
              textposition="inside",
              insidetextanchor="middle",
              textfont=dict(size=10.5, color="#FFFFFF", weight="bold"),
              hovertemplate=(
                  f"<b>Telkomsel (Area 4)</b><br>{tsel_area} dari {tot_area}"
                  f" berita ({tsel_area_pct:.1f}%)<br>{delta_area_lbl}"
                  " berita vs target 70%<extra></extra>"
              ),
          )
      )
      fig_area4.add_trace(
          go.Bar(
              y=["Total Area 4"],
              x=[round(comp_area_pct, 1)],
              name="Kompetitor",
              orientation="h",
              marker_color="#94A3B8",
              text=[
                  f"Kompetitor {comp_area_pct:.1f}% ({comp_area})"
                  if comp_area_pct >= 25
                  else f"{comp_area_pct:.0f}%"
              ],
              textposition="inside",
              insidetextanchor="middle",
              textfont=dict(size=10.5, color="#FFFFFF", weight="bold"),
              hovertemplate=(
                  f"<b>Kompetitor (Area 4)</b><br>{comp_area} dari {tot_area}"
                  f" berita ({comp_area_pct:.1f}%)<extra></extra>"
              ),
          )
      )
      fig_area4.add_vline(
          x=70, line_width=2, line_dash="dash", line_color="#0F172A"
      )
      fig_area4.add_annotation(
          x=70,
          y=1.28,
          yref="paper",
          text="Target 70%",
          showarrow=False,
          font=dict(size=10, color="#0F172A", weight="bold"),
      )
      fig_area4.update_layout(
          barmode="stack",
          height=82,
          margin=dict(t=24, b=4, l=8, r=8),
          showlegend=False,
          xaxis=dict(
              range=[0, 100],
              ticksuffix="%",
              showgrid=False,
              tickfont=dict(size=9.5),
          ),
          yaxis=dict(tickfont=dict(size=11, color="#0F172A", weight="bold")),
          paper_bgcolor="rgba(0,0,0,0)",
          plot_bgcolor="rgba(0,0,0,0)",
      )
      st.plotly_chart(
          fig_area4, use_container_width=True, key="chart_diag_area4_bar"
      )

      st.markdown(
          "<div style='font-size: 10.5px; font-weight: 600; color: #64748B;"
          " border-top: 1px solid #F1F5F9; padding-top: 6px;"
          " margin-top: 2px;'>Surplus / Defisit per Sub-Wilayah (jumlah berita"
          " vs batas 70%)</div>",
          unsafe_allow_html=True,
      )

      # 2. GRAFIK BAWAH: SURPLUS / DEFISIT SULAWESI - KALIMANTAN - PUMA
      scopes = [
          ("Puma", df_7d[df_7d["wilayah_std"] == "Puma"]),
          ("Kalimantan", df_7d[df_7d["wilayah_std"] == "Kalimantan"]),
          ("Sulawesi", df_7d[df_7d["wilayah_std"] == "Sulawesi"]),
      ]
      y_scopes = []
      deltas = []
      bar_colors = []
      bar_texts = []
      hover_infos = []

      for label_sc, df_sc in scopes:
        tsel_n = len(df_sc[df_sc["operator"] == "Telkomsel"])
        comp_n = len(df_sc) - tsel_n
        needed_min = math.ceil((0.7 / 0.3) * comp_n)
        delta_n = tsel_n - needed_min
        share_now = (tsel_n / len(df_sc) * 100.0) if len(df_sc) > 0 else 0.0

        y_scopes.append(label_sc)
        deltas.append(delta_n)
        bar_colors.append("#16a34a" if delta_n >= 0 else "#dc2626")
        bar_texts.append(f"+{delta_n}" if delta_n > 0 else f"{delta_n}")
        hover_infos.append(
            f"Telkomsel: {tsel_n}/{len(df_sc)} ({share_now:.1f}%)<br>"
            f"Batas Min 70%: {needed_min} berita"
        )

      max_abs = max([abs(v) for v in deltas] + [5])
      fig_quota = go.Figure(
          data=[
              go.Bar(
                  y=y_scopes,
                  x=deltas,
                  orientation="h",
                  marker_color=bar_colors,
                  text=bar_texts,
                  textposition="outside",
                  cliponaxis=False,
                  textfont=dict(size=11, color="#0F172A", weight="bold"),
                  customdata=hover_infos,
                  hovertemplate=(
                      "<b>%{y}</b><br>Selisih Kuota: %{text}"
                      " berita<br>%{customdata}<extra></extra>"
                  ),
              )
          ]
      )
      fig_quota.add_vline(x=0, line_width=1.5, line_color="#64748B")
      fig_quota.update_layout(
          height=162,
          margin=dict(t=8, b=4, l=8, r=18),
          xaxis=dict(
              range=[-max_abs * 1.4, max_abs * 1.4],
              showgrid=True,
              gridcolor="#F1F5F9",
              tickfont=dict(size=9.5),
              zeroline=False,
          ),
          yaxis=dict(tickfont=dict(size=11)),
          paper_bgcolor="rgba(0,0,0,0)",
          plot_bgcolor="rgba(0,0,0,0)",
      )
      st.plotly_chart(
          fig_quota, use_container_width=True, key="chart_diag_quota"
      )
    else:
      st.info("Data wilayah 7 hari belum tersedia.")

st.markdown("<div style='margin-top: 16px;'></div>", unsafe_allow_html=True)

# --- BARIS 3: 2 KARTU ANALISIS TERSTRUKTUR (50 / 50) ---
def render_bullets_html(bullets_list):
  if not bullets_list:
    return "<p style='font-size: 13px; color: #64748B;'>Belum ada rincian poin.</p>"
  items_html = []
  for item in bullets_list:
    clean_item = re.sub(r"^[\-\*\•\d\.]+\s*", "", item).strip()
    safe_item = html.escape(clean_item)
    safe_item = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", safe_item)
    items_html.append(f"<li>{safe_item}</li>")
  return f"<ul class='an-bullet-list'>{''.join(items_html)}</ul>"


a1, a2 = st.columns(2)

with a1:
  with st.container(border=True, key="card_analisis_p1"):
    st.markdown(
        "<div style='font-size: 15px; font-weight: 700; color: #0F172A;"
        " margin-bottom: 10px;'>1. Peta Dominasi Topik &amp; Pola Sebaran</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"<div class='an-headline-box'>{html.escape(weekly_analysis['p1_headline'])}</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        render_bullets_html(weekly_analysis["p1_bullets"]),
        unsafe_allow_html=True,
    )

with a2:
  with st.container(border=True, key="card_analisis_p2"):
    st.markdown(
        "<div style='font-size: 15px; font-weight: 700; color: #0F172A;"
        " margin-bottom: 10px;'>2. Taktik Disrupsi Menuju ≥70% SOV</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"<div class='an-headline-box strategy'>{html.escape(weekly_analysis['p2_headline'])}</div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        render_bullets_html(weekly_analysis["p2_bullets"]),
        unsafe_allow_html=True,
    )
