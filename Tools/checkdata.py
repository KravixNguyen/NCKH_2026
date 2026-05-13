import json
import os

def check_structure_in_json(json_path):
    """
    Hàm kiểm tra xem file JSON có chứa cấu trúc pháp luật hay không.
    Trả về True nếu CÓ cấu trúc, False nếu KHÔNG CÓ cấu trúc.
    """
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"❌ Lỗi khi đọc file JSON {json_path}: {e}")
        return False

    # Danh sách các loại cấu trúc chứng tỏ file có phân tầng (bỏ qua preamble)
    target_types = {"part", "chapter", "section", "article", "clause", "point"}

    # Hàm đệ quy duyệt qua các node và children
    def traverse_nodes(nodes):
        for node in nodes:
            # Nếu phát hiện node có type nằm trong danh sách mục tiêu -> Có cấu trúc
            if node.get("type") in target_types:
                return True
            
            # Nếu node này có children, tiếp tục đào sâu vào trong
            if "children" in node and len(node["children"]) > 0:
                if traverse_nodes(node["children"]):
                    return True
                    
        return False # Đi hết cây mà không thấy thì trả về False

    return traverse_nodes(data)

if __name__ == "__main__":
    # Thay đổi đường dẫn này thành thư mục chứa file JSON của bạn
    json_folder = "D:/NCKH/TaskW5/DATA/Outputjson" 
    
    total_files = 0
    unstructured_files = []

    print("Đang quét thư mục JSON, vui lòng đợi...")
    
    for root, dirs, files in os.walk(json_folder):
        for filename in files:
            if filename.lower().endswith(".json"):
                total_files += 1
                json_path = os.path.join(root, filename)
                
                # Nếu hàm trả về False (Không có cấu trúc) thì thêm vào list
                if not check_structure_in_json(json_path):
                    unstructured_files.append(json_path)

    # In kết quả thống kê
    print("\n" + "="*60)
    print(f"📊 BÁO CÁO THỐNG KÊ TÌNH TRẠNG CẤU TRÚC TỪ FILE JSON")
    print("="*60)
    print(f"Tổng số file .json đã quét: {total_files}")
    print(f"Số file CÓ cấu trúc       : {total_files - len(unstructured_files)}")
    print(f"Số file KHÔNG có cấu trúc : {len(unstructured_files)}")
    print("="*60)

    # Hiển thị đường dẫn các file không cấu trúc
    if unstructured_files:
        print("\n📂 DANH SÁCH CÁC FILE JSON KHÔNG CÓ CẤU TRÚC (Chỉ có Preamble hoặc rỗng):")
        for idx, file_path in enumerate(unstructured_files, 1):
            print(f"{idx}. {file_path}")