import streamlit as st
import requests
import pandas as pd
import plotly.express as px
from datetime import date, timedelta
from urllib.parse import urlparse

# Konfigurasi halaman
st.set_page_config(
    page_title="Cloudflare Radar Domain Tracker",
    page_icon="📡",
    layout="wide"
)

BASE_URL = "https://api.cloudflare.com/client/v4/radar"


def normalize_domain(raw_input: str) -> str:
    """Membersihkan input URL menjadi nama domain bersih."""
    cleaned = raw_input.strip().lower()
    if "://" in cleaned:
        cleaned = urlparse(cleaned).netloc
    return cleaned.split("/")[0].removeprefix("www.")


def parse_bucket_rank(bucket: object) -> int | None:
    """Mengembalikan indeks numerik hanya jika bucket berisi angka."""
    if isinstance(bucket, bool):
        return None
    if isinstance(bucket, int):
        return bucket
    if isinstance(bucket, str):
        try:
            return int(bucket)
        except ValueError:
            return None
    return None


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_domain_ranking(domain: str, target_date: str, token: str) -> dict:
    """
    Mengambil data peringkat domain dari endpoint Cloudflare Radar Ranking.
    Catatan: Parameter endpoint v4 dapat berubah sewaktu-waktu sesuai pembaruan Cloudflare.
    """
    url = f"{BASE_URL}/ranking/domain/{domain}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }
    params = {"date": target_date}

    try:
        resp = requests.get(url, headers=headers, params=params, timeout=15)
        data = resp.json()
        if resp.status_code != 200 or not data.get("success"):
            errors = data.get("errors", [{"message": f"HTTP {resp.status_code}"}])
            return {"ok": False, "error": errors[0].get("message", "Unknown API error")}
        return {"ok": True, "data": data.get("result", {})}
    except requests.RequestException as exc:
        return {"ok": False, "error": str(exc)}


def generate_sample_dates(start_dt: date, end_dt: date, step_days: int) -> list[str]:
    """Menghasilkan daftar tanggal YYYY-MM-DD sesuai interval sampling."""
    dates = []
    current = start_dt
    while current <= end_dt:
        dates.append(current.isoformat())
        current += timedelta(days=step_days)
    if dates[-1] != end_dt.isoformat():
        dates.append(end_dt.isoformat())
    return dates


# --- SIDEBAR KONFIGURASI ---
st.sidebar.header("Konfigurasi Target")

default_token = st.secrets.get("CF_RADAR_TOKEN", "")
api_token = st.sidebar.text_input(
    "Cloudflare API Token",
    value=default_token,
    type="password",
    help="Otomatis terisi jika sudah diatur di .streamlit/secrets.toml"
)

uploaded_domains = st.sidebar.file_uploader(
    "Unggah daftar domain (.txt)",
    type=["txt"],
    help="Isi satu domain per baris. Jika file dipilih, daftar manual tidak digunakan."
)

if uploaded_domains is not None:
    try:
        domains_raw = uploaded_domains.getvalue().decode("utf-8-sig")
    except UnicodeDecodeError:
        st.sidebar.error("File TXT harus menggunakan encoding UTF-8.")
        st.stop()
    st.sidebar.caption(f"Menggunakan file: {uploaded_domains.name}")
else:
    domains_raw = st.sidebar.text_area(
        "Atau masukkan domain manual (1 per baris)",
        value="detik.com\nkompas.com",
        height=110
    )

today = date.today()
col_d1, col_d2 = st.sidebar.columns(2)
start_date = col_d1.date_input("Tanggal Mulai", value=today - timedelta(days=14), max_value=today)
end_date = col_d2.date_input("Tanggal Akhir", value=today, max_value=today)

step_days = st.sidebar.slider(
    "Interval Sampling (Hari)",
    min_value=1,
    max_value=7,
    value=2,
    help="Gunakan interval lebih besar untuk rentang panjang agar hemat kuota request API."
)

run_btn = st.sidebar.button("Analisis Trafik & Peringkat", type="primary", use_container_width=True)

# --- AREA UTAMA ---
st.title("📡 OSINT Domain Traffic & Rank Tracker")
st.caption("Sumber telemetri: Cloudflare Radar Ranking API (Top 1.000.000 Global Domains) API Private Account :ekacsetyawan")
st.caption("Developer: ekacsetyawan | GitHub: [eka-radar-trafik-streamlit](https://github.com/ekacsetyawan/eka-radar-trafik-streamlit) | Educational Use Only")

if not run_btn:
    st.info("Masukkan domain target dan rentang tanggal di panel kiri, lalu klik **Analisis Trafik & Peringkat**.")
    st.stop()

if not api_token:
    st.error("API Token belum diisi. Masukkan token pada sidebar atau simpan di `.streamlit/secrets.toml`.")
    st.stop()

if start_date > end_date:
    st.error("Tanggal mulai tidak boleh melebihi tanggal akhir.")
    st.stop()

domains = [normalize_domain(d) for d in domains_raw.splitlines() if d.strip()]
if not domains:
    st.warning("Masukkan minimal satu nama domain yang valid.")
    st.stop()

sample_dates = generate_sample_dates(start_date, end_date, step_days)
records = []
latest_details = {}

progress_bar = st.progress(0, text="Mengambil data dari Cloudflare Radar...")
total_calls = len(domains) * len(sample_dates)
call_idx = 0

for domain in domains:
    for dt_str in sample_dates:
        call_idx += 1
        progress_bar.progress(
            call_idx / total_calls,
            text=f"Memeriksa {domain} pada {dt_str} ({call_idx}/{total_calls})..."
        )
        res = fetch_domain_ranking(domain, dt_str, api_token)

        if not res["ok"]:
            st.warning(f"Gagal mengambil data `{domain}` ({dt_str}): {res['error']}")
            continue

        details = res["data"].get("details_0", {})
        rank_val = details.get("rank")
        bucket_val = details.get("bucket")

        # Bucket dapat berupa rentang seperti '>200000', jadi hanya nilai numerik untuk indeks grafik.
        bucket_rank = parse_bucket_rank(bucket_val)
        effective_rank = rank_val if rank_val is not None else bucket_rank

        records.append({
            "Tanggal": dt_str,
            "Domain": domain,
            "Exact Rank": rank_val,
            "Popularity Bucket": (
                f"Top {bucket_val}" if bucket_rank is not None
                else f"Bucket {bucket_val}" if bucket_val
                else "Di luar Top 1M"
            ),
            "Indeks Peringkat": effective_rank
        })

        # Simpan detail tanggal terakhir untuk ringkasan metadata & lokasi
        if dt_str == sample_dates[-1]:
            latest_details[domain] = details

progress_bar.empty()

if not records:
    st.error("Tidak ada data yang berhasil ditarik. Periksa validitas token atau koneksi jaringan.")
    st.stop()

df = pd.DataFrame(records)

# 1. Ringkasan Metrik Terkini
st.subheader(f"Ringkasan Status pada {sample_dates[-1]}")
metric_cols = st.columns(len(domains))

for idx, domain in enumerate(domains):
    det = latest_details.get(domain, {})
    rank_now = det.get("rank")
    bucket_now = det.get("bucket")
    bucket_rank = parse_bucket_rank(bucket_now)
    categories = [c.get("name") for c in det.get("categories", []) if c.get("name")]

    if rank_now is not None:
        display_val = f"#{rank_now:,}"
    elif bucket_rank is not None:
        display_val = f"Top {bucket_rank:,}"
    elif bucket_now:
        display_val = f"Bucket {bucket_now}"
    else:
        display_val = "Tidak Terindeks (>1M)"

    cat_label = ", ".join(categories[:2]) if categories else "Kategori tidak tersedia"

    metric_cols[idx].metric(
        label=domain,
        value=display_val,
        delta=cat_label,
        delta_color="off"
    )

st.divider()

# 2. Grafik Tren Peringkat
st.subheader("Tren Peringkat Popularitas (Semakin Tinggi Posisi Grafik = Trafik Semakin Besar)")
df_plot = df.dropna(subset=["Indeks Peringkat"])

if df_plot.empty:
    st.warning(
        "Cloudflare tidak memberikan indeks peringkat numerik untuk domain pada rentang tanggal ini, "
        "sehingga tren tidak dapat digambarkan."
    )
else:
    fig = px.line(
        df_plot,
        x="Tanggal",
        y="Indeks Peringkat",
        color="Domain",
        markers=True,
        hover_data=["Exact Rank", "Popularity Bucket"],
        labels={"Indeks Peringkat": "Peringkat / Batas Bucket Global"}
    )
    # Balik sumbu Y karena Peringkat #1 lebih tinggi dibanding #10.000
    fig.update_yaxes(autorange="reversed")
    fig.update_layout(hovermode="x unified")
    st.plotly_chart(fig, use_container_width=True)

# 3. Distribusi Negara Pengakses Teratas
st.subheader("Distribusi Lokasi Pengakses Teratas (Tanggal Akhir)")
loc_cols = st.columns(len(domains))

for idx, domain in enumerate(domains):
    with loc_cols[idx]:
        st.markdown(f"**{domain}**")
        top_locs = latest_details.get(domain, {}).get("top_locations", [])
        if top_locs:
            df_loc = pd.DataFrame(top_locs)
            st.dataframe(df_loc, use_container_width=True, hide_index=True)
        else:
            st.caption("Data distribusi negara tidak tersedia untuk domain ini.")

# 4. Tabel Data & Ekspor CSV
st.subheader("Log Data Historis")
st.dataframe(df, use_container_width=True, hide_index=True)

csv_bytes = df.to_csv(index=False).encode("utf-8")
st.download_button(
    label="Unduh Hasil Analisis (CSV)",
    data=csv_bytes,
    file_name=f"cloudflare_radar_{start_date}_to_{end_date}.csv",
    mime="text/csv"
)

with st.expander("Lihat Raw JSON Response (Tanggal Akhir)"):
    st.json(latest_details)