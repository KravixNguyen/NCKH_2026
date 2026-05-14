import json
import os
import requests
import re

# ─────────────────────────────── CẤU HÌNH ────────────────────────────────────
INPUT_FILE = r'D:\NCKH\TaskW8\Form2.1\metadata_bieu_mau.json'
OUTPUT_FILE = r'D:\NCKH\TaskW8\Form2.1\metadata_bieu_mau_updated.json'

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "gemma2:9b"  
# ─────────────────────────────────────────────────────────────────────────────

def get_dynamic_domain_from_ai(title: str, usage: str, keywords: list) -> str:
    kw_str = ", ".join(keywords)
    
    prompt = f"""Bạn là một chuyên gia quản lý tài liệu hành chính.
Nhiệm vụ: Đọc thông tin biểu mẫu dưới đây và TỰ ĐẶT TÊN cho Lĩnh vực (Domain/Sector) quản lý nhà nước phù hợp nhất.

Thông tin biểu mẫu:
- Tên biểu mẫu: {title}
- Mục đích sử dụng: {usage}
- Từ khóa: {kw_str}

YÊU CẦU BẮT BUỘC: 
- Tên lĩnh vực phải mang tính khái quát cao, ngắn gọn (tuyệt đối không dài quá 5 từ). Ví dụ tốt: "Nông nghiệp", "Y tế", "Quản lý Đất đai", "Năng lượng".
- Chỉ trả về chuỗi JSON, KHÔNG giải thích, KHÔNG thêm bất kỳ văn bản nào khác.
- Định dạng JSON: {{"domain": "tên lĩnh vực bạn tự nghĩ ra"}}
"""

    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "format": "json",
        "stream": False,
        "options": {
            "temperature": 0.3, # Tăng nhẹ nhiệt độ (0.3) để AI có chút không gian sáng tạo từ vựng
            "num_predict": 50
        }
    }

    try:
        res = requests.post(OLLAMA_URL, json=payload, timeout=30)
        if res.status_code == 200:
            txt = res.json().get('response', '{}').strip()
            
            # Lọc lấy khối JSON
            m = re.search(r'\{[\s\S]*?\}', txt)
            if m:
                txt = m.group(0)

            parsed = json.loads(txt)
            domain = parsed.get("domain", "").strip()
            
            # Viết hoa chữ cái đầu cho đẹp đội hình
            if domain:
                return domain.capitalize()
            
    except Exception as e:
        print(f"      [!] Lỗi gọi AI: {e}")

    # Fallback an toàn nếu AI lỗi hoặc không parse được
    return "Hành chính chung"

def main():
    if not os.path.exists(INPUT_FILE):
        print(f"[!] Không tìm thấy file {INPUT_FILE}")
        return

    print("[*] Đang đọc file dữ liệu...")
    with open(INPUT_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    print(f"[*] Đang nhờ AI tự định nghĩa lĩnh vực cho {len(data)} biểu mẫu...\n")
    
    for i, item in enumerate(data, 1):
        title = item.get("form_title", "")
        usage = item.get("usage", "")
        keywords = item.get("keywords", [])
        form_num = item.get("form_number", "")
        
        print(f"[{i}/{len(data)}] Đang phân tích: {form_num} - {title[:40]}...")
        
        domain_value = get_dynamic_domain_from_ai(title, usage, keywords)
        item["domain"] = domain_value
        print(f"   => Lĩnh vực do AI đặt: {domain_value}")
        
        # Cập nhật văn xuôi
        old_text = item.get("text", "")
        if "Thuộc lĩnh vực:" not in old_text:
            item["text"] = f"{old_text} Thuộc lĩnh vực: {domain_value}."

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

    print("\n" + "═"*60)
    print(f"[*] THÀNH CÔNG! Đã phân loại xong.")
    print(f"[*] Dữ liệu mới được lưu tại: {OUTPUT_FILE}")
    print("═"*60)

if __name__ == "__main__":
    main()