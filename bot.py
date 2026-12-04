import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

VN = timezone(timedelta(hours=7))  # giờ Việt Nam
SEEN_FILE = "seen.json"            # nơi ghi nhớ các sự kiện đã thấy


def download(url):
    """Tải nội dung lịch từ link."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as res:
        return res.read().decode("utf-8")


def parse_time(value):
    """Đổi chuỗi thời gian trong lịch thành giờ Việt Nam."""
    if value.endswith("Z"):  # giờ quốc tế (UTC)
        t = datetime.strptime(value, "%Y%m%dT%H%M%SZ")
        return t.replace(tzinfo=timezone.utc).astimezone(VN)
    fmt = "%Y%m%dT%H%M%S" if "T" in value else "%Y%m%d"
    return datetime.strptime(value, fmt).replace(tzinfo=VN)


def parse_calendar(text):
    """Tách file lịch thành danh sách sự kiện."""
    # Dòng dài bị ngắt, dòng nối tiếp bắt đầu bằng dấu cách hoặc tab
    text = text.replace("\r\n", "\n").replace("\n ", "").replace("\n\t", "")
    events, current = [], None
    for line in text.split("\n"):
        if line == "BEGIN:VEVENT":
            current = {}
        elif line == "END:VEVENT" and current is not None:
            if "UID" in current and "DTSTART" in current:
                name = current.get("SUMMARY", "(không tên)")
                name = name.replace("\\,", ",").replace("\\;", ";")
                events.append({
                    "id": current["UID"],
                    "name": name,
                    "course": current.get("CATEGORIES", ""),
                    "time": parse_time(current["DTSTART"]),
                })
            current = None
        elif current is not None and ":" in line:
            key, value = line.split(":", 1)
            current[key.split(";")[0]] = value
    return events


def build_message(events, seen, now):
    """Soạn tin nhắn: các sự kiện sắp tới, đánh dấu mới / đổi giờ."""
    upcoming = sorted((e for e in events if e["time"] >= now),
                      key=lambda e: e["time"])
    lines = [f"📚 Lịch elearning ngày {now:%d/%m/%Y}"]
    if not upcoming:
        lines.append("Không có sự kiện nào sắp tới.")
    for e in upcoming:
        stamp = e["time"].isoformat()
        tag = ""
        if e["id"] not in seen:
            tag = "🆕 "
        elif seen[e["id"]] != stamp:
            tag = "✏️ Đổi giờ: "
        warn = " ⚠️ CÒN DƯỚI 1 NGÀY" if e["time"] - now <= timedelta(days=1) else ""
        course = f" [{e['course']}]" if e["course"] else ""
        lines.append(f"\n{tag}{e['name']}{course}\n⏰ {e['time']:%H:%M %d/%m}{warn}")
    return "\n".join(lines)


def split_message(text, limit=3500):
    """Telegram giới hạn độ dài, nên chia tin dài thành nhiều phần."""
    parts, current = [], ""
    for block in text.split("\n\n"):
        if current and len(current) + len(block) + 2 > limit:
            parts.append(current)
            current = ""
        current = f"{current}\n\n{block}" if current else block[:limit]
    parts.append(current)
    return parts


def send_telegram(token, chat_id, text):
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    urllib.request.urlopen(url, data=data, timeout=30)


def main():
    # Thông tin bí mật được đọc từ biến môi trường, không viết vào code
    calendar_url = os.environ["CALENDAR_URL"]
    token = os.environ["TELEGRAM_TOKEN"]
    chat_id = os.environ["CHAT_ID"]

    text = download(calendar_url)
    if "BEGIN:VCALENDAR" not in text:
        raise SystemExit("Link không trả về lịch. Hãy kiểm tra lại CALENDAR_URL.")
    events = parse_calendar(text)

    seen = {}
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE, encoding="utf-8") as f:
            seen = json.load(f)

    message = build_message(events, seen, datetime.now(VN))
    for part in split_message(message):
        send_telegram(token, chat_id, part)

    # Chỉ ghi nhớ sau khi đã gửi thành công
    seen.update({e["id"]: e["time"].isoformat() for e in events})
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(seen, f, indent=2)


if __name__ == "__main__":
    main()
