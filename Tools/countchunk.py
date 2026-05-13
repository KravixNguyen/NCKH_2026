import os
import json

def count_existing_chunks(folder_path):
    file_stats = {}
    total_all_chunks = 0
    
    # Danh sách để chứa thông tin tất cả các chunk
    all_chunks_list = []
    
    # [MỚI] Danh sách chứa thông tin các file bị lỗi không đọc được
    error_files = []

    if not os.path.exists(folder_path):
        print(f"❌ Thư mục không tồn tại: {folder_path}")
        return

    print(f"🔄 Đang quét thư mục và phân tích độ dài text: {folder_path}...\n")

    for root, dirs, files in os.walk(folder_path):
        for filename in files:
            if filename.lower().endswith(".json"):
                file_path = os.path.join(root, filename)
                
                try:
                    with open(file_path, "r", encoding="utf-8") as f:
                        chunks_data = json.load(f)
                        
                        if isinstance(chunks_data, list):
                            chunk_count = len(chunks_data)
                            
                            for idx, chunk in enumerate(chunks_data):
                                text = ""
                                meta = {}
                                
                                if isinstance(chunk, dict):
                                    text = chunk.get("text", "")
                                    meta = chunk.get("metadata", {})
                                elif isinstance(chunk, str):
                                    text = chunk
                                
                                current_len = len(text)
                                
                                all_chunks_list.append({
                                    "length": current_len,
                                    "filename": filename,
                                    "chunk_index": idx + 1, 
                                    "meta": meta,
                                    "snippet": text[:100].replace("\n", " ") + "..." if len(text) > 100 else text.replace("\n", " ")
                                })
                        else:
                            chunk_count = 1 if isinstance(chunks_data, dict) else 0

                        file_stats[filename] = chunk_count
                        total_all_chunks += chunk_count
                        
                except Exception as e:
                    file_stats[filename] = "Lỗi đọc file"
                    # [MỚI] Ghi nhận file lỗi vào danh sách thay vì chỉ in ra màn hình
                    error_files.append({
                        "filename": filename,
                        "error_detail": str(e)
                    })

    # =====================================================================
    # IN BÁO CÁO TỔNG QUAN
    # =====================================================================
    print("=" * 110)
    print(f"📊 THỐNG KÊ TỔNG: {len(file_stats)} files | {total_all_chunks} chunks")
    print("=" * 110)

    if all_chunks_list:
        # Sắp xếp danh sách theo chiều dài (length) tăng dần
        all_chunks_list.sort(key=lambda x: x["length"])

        # =====================================================================
        # IN 50 CHUNK CÓ TEXT NGẮN NHẤT
        # =====================================================================
        print("\n TOP 50 CHUNK CÓ ĐỘ DÀI TEXT NGẮN NHẤT")
        print("-" * 110)
        print(f"{'STT':<4} | {'Độ dài':<7} | {'Tên file':<30} | {'Vị trí (Chunk)':<15} | {'Nội dung trích'}")
        print("-" * 110)

        for i, item in enumerate(all_chunks_list[:200]):
            stt = i + 1
            length = item["length"]
            fname = item["filename"]
            chunk_index = item["chunk_index"]
            
            fname_display = (fname[:27] + "..") if len(fname) > 27 else fname
            snippet = item["snippet"]
            
            print(f"{stt:<4} | {length:<7} | {fname_display:<30} | {f'Thứ {chunk_index}':<15} | {snippet}")
        
        print("-" * 110)

        # =====================================================================
        # 🌟 IN CHUNK CÓ TEXT DÀI NHẤT
        # =====================================================================
        print("\n CHUNK CÓ ĐỘ DÀI TEXT DÀI NHẤT")
        print("-" * 110)
        print(f"{'Độ dài':<7} | {'Tên file':<30} | {'Vị trí (Chunk)':<15} | {'Nội dung trích'}")
        print("-" * 110)

        # Lấy phần tử cuối cùng trong list đã sort (dài nhất)
        longest_chunk = all_chunks_list[-1]

        length = longest_chunk["length"]
        fname = longest_chunk["filename"]
        chunk_index = longest_chunk["chunk_index"]
        
        fname_display = (fname[:27] + "..") if len(fname) > 27 else fname
        snippet = longest_chunk["snippet"]
        
        print(f"{length:<7} | {fname_display:<30} | {f'Thứ {chunk_index}':<15} | {snippet}")
        print("-" * 110)

    else:
        print(" Không tìm thấy dữ liệu chunk hợp lệ.")

    # =====================================================================
    #  IN DANH SÁCH FILE LỖI (KHÔNG MỞ ĐƯỢC)
    # =====================================================================
    if error_files:
        print("\n DANH SÁCH CÁC FILE KHÔNG THỂ MỞ HOẶC ĐỌC ĐƯỢC")
        print("-" * 110)
        print(f"{'STT':<4} | {'Tên file':<35} | {'Chi tiết lỗi'}")
        print("-" * 110)
        
        for i, err in enumerate(error_files):
            stt = i + 1
            fname = err["filename"]
            fname_display = (fname[:32] + "..") if len(fname) > 32 else fname
            error_detail = err["error_detail"]
            
            print(f"{stt:<4} | {fname_display:<35} | {error_detail}")
        print("-" * 110)
        print(f"Tổng cộng có {len(error_files)} file bị lỗi.")
    else:
        print("\n✅ Không có file nào bị lỗi trong quá trình đọc!")

if __name__ == "__main__":
    # Trỏ đúng vào thư mục Outputchunking của bạn
    target_folder = "D:/NCKH/TaskW5/DATA/Outputchunking"
    
    count_existing_chunks(target_folder)