import requests
from bs4 import BeautifulSoup
import os
import json
import re
from datetime import datetime
import time
import pdfkit

class VBP_Premium_Crawler:
    def __init__(self, path_wkhtmltopdf=None):
        self.path_wkhtmltopdf = path_wkhtmltopdf or r'C:\Program Files\wkhtmltopdf\bin\wkhtmltopdf.exe'
        try:
            self.config = pdfkit.configuration(wkhtmltopdf=self.path_wkhtmltopdf)
        except OSError:
            raise OSError(f"❌ Không tìm thấy wkhtmltopdf tại: {self.path_wkhtmltopdf}")

        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36"
        }

        self.premium_css = """
        @page {
            size: A4;
            margin: 20mm 15mm 20mm 20mm;
        }
        body {
            font-family: "Times New Roman", Times, serif;
            font-size: 14pt;
            line-height: 1.25;
            color: #000;
        }
        
        p, div, h1, h2, h3, h4, h5, h6 { 
            margin: 0; 
            padding: 0; 
            padding-bottom: 2px; 
        }
        
        p[align="center"] { text-align: center !important; justify-content: center; }
        p[align="right"] { text-align: right !important; }
        p[align="left"] { text-align: left !important; }
        
        h1, h2, h3, h4, b, strong {
            page-break-after: avoid; 
            font-weight: bold;
        }

        table {
            width: 100%;
            border-collapse: collapse; 
            font-size: 13pt;
            margin-top: 10px;
            margin-bottom: 15px;
            page-break-inside: auto; 
        }
        tr { page-break-inside: avoid; page-break-after: auto; }
        th, td { border: 1px solid #000; padding: 5px; }
        th { background-color: #f2f2f2; font-weight: bold; text-align: center; }
        """

    def crawl_premium_chunk_and_export_pdf(self, url, save_directory, file_name):
        if not os.path.exists(save_directory):
            os.makedirs(save_directory)
        
        json_path = os.path.join(save_directory, file_name)
        print(f"Đang cào và xử lý dữ liệu từ: {url}...")
        
        try:
            response = requests.get(url, headers=self.headers)
            response.raise_for_status()
            
            response.encoding = 'utf-8' 
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # ==============================================================
            # TÌM KIẾM LINH HOẠT VÀ DEBUG ANTI-BOT
            # ==============================================================
            content_div = (
                soup.find('div', class_='toanvancontent') or 
                soup.find('div', id='toanvancontent') or 
                soup.find('div', class_='content1') or
                soup.find('div', id='content1')
            )
            
            if not content_div:
                print("❌ Không tìm thấy thẻ div chứa nội dung luật.")
                debug_path = os.path.join(save_directory, "debug_error.html")
                with open(debug_path, "w", encoding="utf-8") as f:
                    f.write(response.text)
                print(f"⚠️ Đã lưu HTML bị lỗi vào: {debug_path} (Hãy mở ra xem có bị chặn Captcha không)")
                return

            # ==============================================================
            # LÀM SẠCH DOM - CHỐNG KHOẢNG TRẮNG
            # ==============================================================
            for descendant in content_div.find_all(True):
                if descendant.string:
                    descendant.string = descendant.string.replace('&nbsp;', ' ').replace('&#160;', ' ')
                if descendant.has_attr('align'):
                    align_val = descendant['align']
                    descendant['style'] = descendant.get('style', '') + f'; text-align: {align_val} !important;'

            for tag in content_div.find_all(['p', 'div', 'span', 'b', 'i', 'font']):
                text_content = tag.get_text(strip=True)
                if not text_content and not tag.find(['table', 'img']):
                    tag.decompose()

            for br in content_div.find_all('br'):
                next_s = br.next_sibling
                while next_s and (isinstance(next_s, str) and not next_s.strip() or getattr(next_s, 'name', None) == 'br'):
                    next_node = next_s.next_sibling
                    if getattr(next_s, 'name', None) == 'br' or isinstance(next_s, str):
                        if not isinstance(next_s, str) or not next_s.strip():
                            next_s.extract() 
                    next_s = next_node

            chunks = []
            form_counter = 1 
            current_admin_form_blocks = []
            in_form_scope = False
            
            # ==============================================================
            # GOM FORM VÀ BẢNG BIỂU
            # ==============================================================
            for tag in content_div.find_all(recursive=False):
                if not tag.name:
                    continue
                
                text = tag.get_text(strip=True)
                
                is_form_trigger = "Mẫu số" in text or "Hoá đơn" in text or "Hóa đơn" in text or re.search(r'[\._]{5,}', text) or tag.name == 'table'
                is_end_trigger = tag.name in ['h3', 'h2'] and "Điều" not in text

                if not in_form_scope and is_form_trigger:
                    in_form_scope = True

                if in_form_scope and is_end_trigger:
                     pdf_path = self.create_pdf(current_admin_form_blocks, save_directory, form_counter, soup)
                     if pdf_path:
                         chunks.append(self.create_rag_chunk(current_admin_form_blocks, pdf_path, form_counter))
                         for block in current_admin_form_blocks:
                             if block.name != 'div': 
                                 block.decompose() 
                         current_admin_form_blocks = []
                         in_form_scope = False
                         form_counter += 1
                     continue

                if in_form_scope:
                    is_header = re.search(r'(mẫu số|mẫu đơn|hoá đơn|hóa đơn|cộng hòa xã hội)', text, re.IGNORECASE)
                    
                    if tag.name != 'table' and is_header:
                        if len(current_admin_form_blocks) > 0:
                            prev_text = current_admin_form_blocks[-1].get_text(strip=True)
                            if not re.search(r'(mẫu số|mẫu đơn|hoá đơn|hóa đơn|cộng hòa xã hội)', prev_text, re.IGNORECASE):
                                break_div = soup.new_tag('div', style="page-break-before: always;")
                                current_admin_form_blocks.append(break_div)
                    
                    current_admin_form_blocks.append(tag)
            
            if current_admin_form_blocks:
                 pdf_path = self.create_pdf(current_admin_form_blocks, save_directory, form_counter, soup)
                 if pdf_path:
                     chunks.append(self.create_rag_chunk(current_admin_form_blocks, pdf_path, form_counter))
                     for block in current_admin_form_blocks:
                         if block.name != 'div':
                             block.decompose()

            # ==============================================================
            # XỬ LÝ TEXT CHO DATABASE
            # ==============================================================
            raw_remaining_text = content_div.get_text(separator='\n', strip=True)
            remaining_text = re.sub(r'\n{2,}', '\n', raw_remaining_text) 
            
            chunks.append({
                "chunk_type": "noi_dung_luat",
                "chunk_id": "main_text",
                "content": remaining_text
            })

            document_data = {
                "metadata": {"source_url": url, "crawl_timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")},
                "extracted_chunks": chunks
            }
                
            with open(json_path, "w", encoding="utf-8") as json_file:
                json.dump(document_data, json_file, ensure_ascii=False, indent=4)
                
            print(f"✅ Đã lưu file JSON chunking HOÀN THIỆN tại: {json_path}")
            
        except requests.exceptions.HTTPError as he:
            print(f"❌ HTTPError: Tải trang thất bại - Mã lỗi {he.response.status_code}")
        except Exception as e:
            print(f"❌ Lỗi trong quá trình thực thi: {e}")

    def create_pdf(self, soup_blocks, save_directory, counter, soup):
         if not soup_blocks: return None
             
         pdf_filename = f"BieuMau_V6_{counter}_{datetime.now().strftime('%Y%m%d%H%M%S')}.pdf"
         pdf_full_path = os.path.join(save_directory, pdf_filename)
         
         raw_html_blocks_string = "".join([str(block) for block in soup_blocks])
         
         html_for_pdf = f"""
         <!DOCTYPE html>
         <html>
         <head><meta charset="UTF-8"><style>{self.premium_css}</style></head>
         <body>
             <div class="premium-form-container">
                {raw_html_blocks_string}
             </div>
         </body>
         </html>
         """
         
         try:
             options = {'encoding': "UTF-8", 'load-error-handling': 'ignore'}
             pdfkit.from_string(html_for_pdf, pdf_full_path, configuration=self.config, options=options)
             print(f"📄 Đã tạo file PDF tại: {pdf_full_path}")
             return pdf_full_path
         except Exception as e:
             print(f"❌ Lỗi khi tạo PDF: {e}")
             return None

    def create_rag_chunk(self, soup_blocks, pdf_path, counter):
         if not soup_blocks: return None
             
         rag_form_content = []
         for block in soup_blocks:
             if block.name == 'div' and 'page-break-before' in block.get('style', ''): continue
             rag_text = re.sub(r'[\._]{4,}', '[ĐIỀN_THÔNG_TIN]', block.get_text(separator=' ', strip=True))
             rag_text = re.sub(r'[ \t]+', ' ', rag_text)
             if rag_text: rag_form_content.append(rag_text)
         
         return {
             "chunk_type": "bieu_mau_table_caocao",
             "chunk_id": f"form_table_{counter}",
             "content_for_rag": "\n".join(rag_form_content),
             "pdf_attachment_path": pdf_path 
         }

# =========================================================================
# KHỐI THỰC THI CHƯƠNG TRÌNH
# =========================================================================
url_test = "https://vbpl.vn/TW/Pages/vbpq-toanvan.aspx?ItemID=6685"
thu_muc_luu = r"D:\NCKH\TaskW8\PremiumProcessedData" 
path_wkhtml_user = r'C:\Program Files\wkhtmltopdf\bin\wkhtmltopdf.exe'
ten_file = "ThongTu_09_1999_V6_Final.json" 

try:
    crawler = VBP_Premium_Crawler(path_wkhtmltopdf=path_wkhtml_user)
    # Nghỉ 2 giây trước khi chạy để tránh bị vbpl.vn quét IP chặn truy cập
    time.sleep(2) 
    crawler.crawl_premium_chunk_and_export_pdf(url_test, thu_muc_luu, ten_file)
except OSError as oe:
    print(f"❌ Lỗi OSError: {oe}")
except Exception as e:
    print(f"❌ Lỗi không xác định: {e}")