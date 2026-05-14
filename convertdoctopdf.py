import os
import time
import multiprocessing
from pathlib import Path

try:
    from docx2pdf import convert as docx2pdf_convert
    import win32print
except ImportError:
    print("Vui lòng cài đặt thư viện: pip install docx2pdf pywin32")
    exit()

# ─────────────────────────────── CẤU HÌNH ────────────────────────────────────
INPUT_DIR  = Path(r"D:\NCKH\TaskW8\DATA_TAI_VE\Chung") 
OUTPUT_DIR = Path(r"D:\NCKH\TaskW8\DATA_TAI_VE\PDF")
TIMEOUT_SECONDS = 40  # Thời gian tối đa cho 1 file (giây)
# ─────────────────────────────────────────────────────────────────────────────

def bypass_printer_issue():
    try:
        current_printer = win32print.GetDefaultPrinter()
        printers = [p[2] for p in win32print.EnumPrinters(win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS)]
        virtual_printer = next((p for p in printers if "Print to PDF" in p or "XPS Document Writer" in p), None)
        if virtual_printer and current_printer != virtual_printer:
            win32print.SetDefaultPrinter(virtual_printer)
            time.sleep(1)
            return current_printer
    except: pass
    return None

def restore_printer(original_printer):
    if original_printer:
        try: win32print.SetDefaultPrinter(original_printer)
        except: pass

def kill_word_processes():
    """Hàm dọn dẹp các tiến trình Word bị treo trong hệ thống"""
    os.system("taskkill /F /IM WINWORD.EXE >nul 2>&1")

def _convert_worker(docx_path, pdf_path):
    """Hàm chạy độc lập để convert"""
    try:
        docx2pdf_convert(docx_path, pdf_path)
    except Exception as e:
        print(f"      [Lỗi bên trong COM]: {e}")

def main():
    output_dir = OUTPUT_DIR
    output_dir.mkdir(parents=True, exist_ok=True)
    
    docx_files = sorted(INPUT_DIR.rglob("*.docx"))
    if not docx_files:
        print("[-] Không có file .docx nào!")
        return

    print(f"[*] Tìm thấy {len(docx_files)} file .docx.")
    print("─" * 70)

    orig_printer = bypass_printer_issue()
    kill_word_processes()
    
    success_count = 0
    error_count = 0
    timeout_count = 0
    skip_count = 0  # <--- Biến đếm số file được bỏ qua

    try:
        for docx_path in docx_files:
            rel_path = docx_path.relative_to(INPUT_DIR)
            target_pdf = output_dir / rel_path.with_suffix(".pdf")
            
            # --- TÍNH NĂNG MỚI: BỎ QUA NẾU FILE ĐÃ TỒN TẠI ---
            if target_pdf.exists():
                print(f" => Đã tồn tại, BỎ QUA : {rel_path}")
                skip_count += 1
                continue
            # ------------------------------------------------

            # Tạo thư mục con nếu chưa có (Ví dụ: PDF/Luat)
            target_pdf.parent.mkdir(parents=True, exist_ok=True)
            
            print(f" -> Đang xử lý: {rel_path}")

            # Khởi tạo một tiến trình con (Process) để thực hiện convert
            p = multiprocessing.Process(target=_convert_worker, args=(str(docx_path), str(target_pdf)))
            p.start()
            
            # Đợi tối đa TIMEOUT_SECONDS
            p.join(TIMEOUT_SECONDS)

            if p.is_alive():
                print(f"    [!] QUÁ THỜI GIAN ({TIMEOUT_SECONDS}s). BỎ QUA!")
                p.terminate()  
                p.join()
                kill_word_processes()  
                timeout_count += 1
                
                # Cố gắng xóa file PDF bị lỗi sinh ra một nửa (nếu có)
                if target_pdf.exists():
                    try: os.remove(target_pdf)
                    except: pass
            elif p.exitcode == 0:
                print(f"    => OK: {target_pdf.relative_to(output_dir.parent)}")
                success_count += 1
            else:
                print(f"    [!] Lỗi chuyển đổi (File hỏng hoặc không đọc được)")
                error_count += 1
                
    except KeyboardInterrupt:
        print("\n[*] Người dùng chủ động dừng chương trình!")
    finally:
        print("─" * 70)
        restore_printer(orig_printer)
        kill_word_processes()

    print(f"[*] HOÀN TẤT! Thành công: {success_count} | Đã bỏ qua (đã có sẵn): {skip_count} | Lỗi: {error_count} | Bị treo: {timeout_count}")

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()