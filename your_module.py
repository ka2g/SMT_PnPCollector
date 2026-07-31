import logging
import os
import re
from datetime import datetime
from io import StringIO

import pandas as pd
from openpyxl import load_workbook

logger = logging.getLogger(__name__)

# archive/SMTPnPLog-SAMPLE.csv 기준
FINAL_COLUMNS = [
    "Date", "Year", "Month", "Day", "Line",
    "PartNumber", "Usage", "Placed", "Wasted",
    "PickupError", "RecognitionError", "SplicingError", "ProErr", "Etc",
    "Package", "WeekNum", "Cost", "ErrorRate", "Spec", "cost2",
]

ASM_LINE_SHEETS = {
    "KOREAHITEK-A_LINE": "A",
    "KOREAHITEK-B_LINE": "B",
}


def parse_panasonic_csv_aggregated(file_path, keyword="Pickup Count per Feeder"):
    with open(file_path, "r", encoding="cp932") as f:
        lines = f.readlines()

    start_idx = -1
    for i, line in enumerate(lines):
        if keyword in line:
            start_idx = i
            break
    if start_idx == -1:
        raise ValueError(f"'{keyword}'를 포함한 구간을 찾을 수 없습니다.")

    section_text = "".join(lines[start_idx + 1 :])
    df = pd.read_csv(StringIO(section_text), dtype=str, on_bad_lines="skip")

    df = df[df["LOT"].str.lower() == "all"]
    df = df.dropna(subset=["Part Number"])

    df = df.rename(
        columns={
            "Part Number": "PartNumber",
            "Pickup Count": "Usage",
            "Error Count": "Wasted",
            "Pickup Error Count": "PickupError",
            "Recognition Error Count": "RecognitionError",
        }
    )

    for col in ["Usage", "Wasted", "PickupError", "RecognitionError"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)

    df["CPN"] = df["PartNumber"].str.extract(r"_(C\d{3}-\d{2}-\d{3})")
    df["_source_file"] = file_path

    summary = df.groupby(["PartNumber", "CPN", "_source_file"], as_index=False).agg(
        {
            "Usage": "sum",
            "Wasted": "sum",
            "PickupError": "sum",
            "RecognitionError": "sum",
        }
    )
    summary["Placed"] = summary["Usage"] - summary["Wasted"]
    summary["Etc"] = summary["Wasted"] - summary["PickupError"] - summary["RecognitionError"]
    return summary


def parse_samsung_log_file(file_path):
    with open(file_path, "r", encoding="cp932") as f:
        lines = f.readlines()

    if lines:
        if lines[0].strip().startswith("VERSION:"):
            lines = lines[1:]
        elif not lines[0].strip().startswith("["):
            lines = lines[1:]

    capture = False
    data = []

    for line in lines:
        if line.strip().startswith("["):
            capture = "[Tape Feeder]" in line
            continue

        if capture and "," in line:
            parts = line.strip().split(",")
            try:
                if len(parts) >= 9 and parts[2]:
                    partnumber = parts[2]
                    usage = int(parts[3])
                    placed = int(parts[5])
                    pickuperr = int(parts[6])
                    recogerr = int(parts[7])
                elif len(parts) >= 8 and parts[1]:
                    partnumber = parts[1]
                    usage = int(parts[2])
                    placed = int(parts[4])
                    pickuperr = int(parts[6])
                    recogerr = int(parts[7])
                else:
                    continue

                cpn_match = partnumber.split("_")[-1] if "_" in partnumber else None
                wasted = usage - placed
                data.append(
                    {
                        "PartNumber": partnumber,
                        "CPN": cpn_match,
                        "Usage": usage,
                        "Placed": placed,
                        "Wasted": wasted,
                        "PickupError": pickuperr,
                        "RecognitionError": recogerr,
                        "Etc": wasted - pickuperr - recogerr,
                        "_source_file": file_path,
                    }
                )
            except Exception:
                continue

    df = pd.DataFrame(data)
    if df.empty:
        return pd.DataFrame(
            columns=[
                "PartNumber", "CPN", "Usage", "Placed", "Wasted",
                "PickupError", "RecognitionError", "Etc", "_source_file",
            ]
        )

    summary = df.groupby(["PartNumber", "CPN"], as_index=False).agg(
        {
            "Usage": "sum",
            "Placed": "sum",
            "Wasted": "sum",
            "PickupError": "sum",
            "RecognitionError": "sum",
            "Etc": "sum",
        }
    )
    summary["_source_file"] = file_path
    return summary


def _parse_asm_date(filename: str, m3_value) -> datetime:
    """파일명 (25Jul2026) 또는 M3(July 25, 2026)에서 날짜 추출."""
    m = re.search(r"\((\d{1,2}[A-Za-z]{3}\d{4})\)", filename)
    if m:
        try:
            return datetime.strptime(m.group(1), "%d%b%Y")
        except ValueError:
            pass

    if m3_value is not None:
        text = str(m3_value).strip()
        for fmt in ("%B %d, %Y", "%d-%b-%Y", "%Y-%m-%d", "%m/%d/%Y"):
            try:
                return datetime.strptime(text, fmt)
            except ValueError:
                continue

    return datetime(1970, 1, 1)


def _parse_asm_line(b3_value, default_line: str) -> str:
    """B3 예: (KOREAHITEK\\A_LINE) → A"""
    if b3_value is None:
        return default_line
    text = str(b3_value).upper()
    m = re.search(r"([AB])_LINE", text)
    if m:
        return m.group(1)
    m = re.search(r"\\([AB])(?:_|$|\))", text)
    if m:
        return m.group(1)
    return default_line


def parse_asm_excel_file(file_path: str) -> pd.DataFrame:
    """
    신규 ASM day.xlsx 형식.
    - 시트: KOREAHITEK-A_LINE, KOREAHITEK-B_LINE
    - 표 헤더: B85
    - H=PartNumber, I=Usage, J=Wasted, K=PickupError, N=RecognitionError,
      S=SplicingError, T=ProErr
    - Placed = Usage - Wasted
    - Etc = Wasted - PickupError - RecognitionError - SplicingError - ProErr
    """
    filename = os.path.basename(file_path)
    wb = load_workbook(file_path, read_only=True, data_only=True)
    try:
        missing = [s for s in ASM_LINE_SHEETS if s not in wb.sheetnames]
        if len(missing) == len(ASM_LINE_SHEETS):
            raise ValueError(
                f"ASM line sheets not found in {filename}. "
                f"sheets={wb.sheetnames}"
            )

        frames = []
        for sheet_name, default_line in ASM_LINE_SHEETS.items():
            if sheet_name not in wb.sheetnames:
                logger.warning("Sheet missing, skip: %s", sheet_name)
                continue

            ws = wb[sheet_name]
            b3 = ws["B3"].value
            m3 = ws["M3"].value
            date_parsed = _parse_asm_date(filename, m3)
            line = _parse_asm_line(b3, default_line)

            rows = []
            # row tuple: 0=A ... 7=H, 8=I, 9=J, 10=K, 13=N, 18=S, 19=T
            for row in ws.iter_rows(min_row=86, max_col=20, values_only=True):
                part = row[7]
                if part is None or str(part).strip() == "":
                    continue
                part_s = str(part).strip()
                if part_s.upper() in {"COMPONENT", "PARTNUMBER", "PART NUMBER"}:
                    continue

                def _num(idx):
                    try:
                        v = row[idx]
                        if v is None or v == "":
                            return 0
                        return int(float(v))
                    except (TypeError, ValueError):
                        return 0

                usage = _num(8)
                wasted = _num(9)
                pickup = _num(10)
                recog = _num(13)
                splicing = _num(18)
                proerr = _num(19)
                placed = usage - wasted
                etc = wasted - pickup - recog - splicing - proerr

                rows.append(
                    {
                        "PartNumber": part_s,
                        "CPN": part_s,
                        "Usage": usage,
                        "Placed": placed,
                        "Wasted": wasted,
                        "PickupError": pickup,
                        "RecognitionError": recog,
                        "SplicingError": splicing,
                        "ProErr": proerr,
                        "Etc": etc,
                        "Date": date_parsed.strftime("%Y-%m-%d"),
                        "Year": date_parsed.year,
                        "Month": date_parsed.month,
                        "Day": date_parsed.day,
                        "Line": line,
                        "WeekNum": date_parsed.isocalendar().week,
                        "_source_file": file_path,
                    }
                )

            if not rows:
                continue

            sheet_df = pd.DataFrame(rows)
            # 동일 파트 다중 설비 행 → 합산
            sheet_df = sheet_df.groupby(
                ["PartNumber", "CPN", "Date", "Year", "Month", "Day", "Line", "WeekNum", "_source_file"],
                as_index=False,
            ).agg(
                {
                    "Usage": "sum",
                    "Placed": "sum",
                    "Wasted": "sum",
                    "PickupError": "sum",
                    "RecognitionError": "sum",
                    "SplicingError": "sum",
                    "ProErr": "sum",
                    "Etc": "sum",
                }
            )
            frames.append(sheet_df)

        if not frames:
            return pd.DataFrame(
                columns=[
                    "PartNumber", "CPN", "Usage", "Placed", "Wasted",
                    "PickupError", "RecognitionError", "SplicingError", "ProErr", "Etc",
                    "Date", "Year", "Month", "Day", "Line", "WeekNum", "_source_file",
                ]
            )
        return pd.concat(frames, ignore_index=True)
    finally:
        wb.close()


def load_partmaster(partmaster_path):
    """
    PartMaster 로드.
    SAMPLE 기준 Package 컬럼 = partmaster의 Package2,
    Spec/Cost = Spec/Cost. 조인 키 = Part No. (CPN)
    """
    raw = pd.read_csv(partmaster_path, encoding="euc-kr")
    cols = {c.strip(): c for c in raw.columns}

    if "Part No." in cols or "CPN" in cols:
        cpn_col = cols.get("CPN", cols.get("Part No."))
        # 기존 로직: columns [0,2,3,4] → Package2를 Package로 사용
        pkg_col = cols.get("Package2", cols.get("Package"))
        partmaster = pd.DataFrame(
            {
                "CPN": raw[cpn_col].astype(str).str.strip(),
                "Package": raw[pkg_col].astype(str) if pkg_col else "",
                "Spec": raw[cols["Spec"]] if "Spec" in cols else "",
                "Cost": raw[cols["Cost"]] if "Cost" in cols else 0,
            }
        )
    else:
        raw = pd.read_csv(partmaster_path, encoding="euc-kr", header=None)
        partmaster = raw[[0, 2, 3, 4]].copy()
        partmaster.columns = ["CPN", "Package", "Spec", "Cost"]
        partmaster["CPN"] = partmaster["CPN"].astype(str).str.strip()

    partmaster["Spec"] = (
        partmaster["Spec"].astype(str).str.replace(",", " ", regex=False)
    )
    partmaster = partmaster.drop_duplicates(subset=["CPN"], keep="first")
    return partmaster


def merge_partmaster_by_cpn(df_parts, partmaster_path, partmaster_df=None):
    if "_source_file" not in df_parts.columns:
        raise ValueError("Expected _source_file column is missing before merge.")

    df = df_parts.copy()
    df["CPN"] = df["CPN"].astype(str).str.strip()
    partmaster = partmaster_df if partmaster_df is not None else load_partmaster(partmaster_path)
    return pd.merge(df, partmaster, on="CPN", how="left")


def _extract_line_from_path(src_file: str) -> str:
    parts = src_file.replace("\\", "/").split("/")
    for p in reversed(parts):
        if p.upper() in {"C", "D", "A", "B", "E", "F"}:
            return p.upper()
        if p.isdigit():
            return p
    return "?"


def _meta_from_hanwha_log(src_file: str):
    filename = os.path.basename(src_file)
    date_match = [s for s in filename.split("_") if len(s) == 14 and s.isdigit()]
    date_str = date_match[0][:8] if date_match else "19700101"
    try:
        date_fmt = datetime.strptime(date_str, "%Y%m%d")
    except ValueError:
        date_fmt = datetime(1970, 1, 1)

    return {
        "Date": date_fmt.strftime("%Y-%m-%d"),
        "Year": date_fmt.year,
        "Month": date_fmt.month,
        "Day": date_fmt.day,
        "Line": _extract_line_from_path(src_file),
        "WeekNum": date_fmt.isocalendar().week,
    }


def normalize_dataframe(df: pd.DataFrame, source: str) -> pd.DataFrame:
    """파싱+partmaster 결과를 SAMPLE 스키마로 정규화."""
    df = df.copy()
    frames = []

    for src_file in df["_source_file"].unique():
        temp = df[df["_source_file"] == src_file].copy()
        filename = os.path.basename(str(src_file)).lower()

        if filename.endswith(".log"):
            meta = _meta_from_hanwha_log(str(src_file))
            for k, v in meta.items():
                temp[k] = v
            # SAMPLE: 한화 PartNumber = CPN
            temp["PartNumber"] = temp["CPN"]
        elif filename.endswith(".xlsx") or filename.endswith(".xls"):
            if "Date" not in temp.columns:
                temp["Date"] = "1970-01-01"
                temp["Year"] = 1970
                temp["Month"] = 1
                temp["Day"] = 1
                temp["WeekNum"] = 1
            if "Line" not in temp.columns:
                temp["Line"] = _extract_line_from_path(str(src_file))
        elif filename.endswith(".csv"):
            date_str = os.path.basename(str(src_file))[:8]
            try:
                date_fmt = datetime.strptime(date_str, "%Y%m%d")
            except ValueError:
                date_fmt = datetime(1970, 1, 1)
            temp["Date"] = date_fmt.strftime("%Y-%m-%d")
            temp["Year"] = date_fmt.year
            temp["Month"] = date_fmt.month
            temp["Day"] = date_fmt.day
            temp["Line"] = _extract_line_from_path(str(src_file))
            temp["WeekNum"] = date_fmt.isocalendar().week
            if "CPN" in temp.columns:
                temp["PartNumber"] = temp["CPN"]

        usage = pd.to_numeric(temp["Usage"], errors="coerce").fillna(0)
        pickup = pd.to_numeric(temp["PickupError"], errors="coerce").fillna(0)
        recog = pd.to_numeric(temp["RecognitionError"], errors="coerce").fillna(0)
        temp["ErrorRate"] = ((pickup + recog) / usage.replace(0, pd.NA)).fillna(0).round(6)

        if "SplicingError" not in temp.columns:
            temp["SplicingError"] = 0
        if "ProErr" not in temp.columns:
            temp["ProErr"] = 0

        # Cost = 단가(partmaster) × Wasted
        if "Cost" in temp.columns:
            unit = pd.to_numeric(temp["Cost"], errors="coerce").fillna(0).astype(float)
            wasted = pd.to_numeric(temp["Wasted"], errors="coerce").fillna(0)
            temp["Cost"] = (unit * wasted).astype(int)
        else:
            temp["Cost"] = 0

        for col in ("Package", "Spec"):
            if col not in temp.columns:
                temp[col] = ""
            else:
                temp[col] = temp[col].fillna("").astype(str).replace("nan", "")

        temp["cost2"] = pd.NA
        frames.append(temp)

    if not frames:
        return pd.DataFrame(columns=FINAL_COLUMNS)

    out = pd.concat(frames, ignore_index=True)
    for col in FINAL_COLUMNS:
        if col not in out.columns:
            if col in ("Package", "Spec", "Date", "Line", "PartNumber"):
                out[col] = ""
            elif col == "cost2":
                out[col] = pd.NA
            else:
                out[col] = 0
    return out[FINAL_COLUMNS]


def export_to_log_csv_v2(df, output_path, file_path):
    """하위 호환용. 신규 파이프라인은 normalize + parquet 사용."""
    source = "hanwha" if str(file_path).lower().endswith(".log") else "asm"
    df_final = normalize_dataframe(df, source=source)

    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    write_header = not os.path.exists(output_path)
    df_final.to_csv(
        output_path, mode="a", header=write_header, index=False, encoding="utf-8-sig"
    )
