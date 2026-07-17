import os
import io
from jinja2 import Environment, FileSystemLoader
from playwright.async_api import async_playwright
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side

TEMPLATE_DIR = os.path.join(os.path.dirname(__file__), "templates")
env = Environment(loader=FileSystemLoader(TEMPLATE_DIR))

def run_in_new_thread(coro):
    import sys
    import threading
    import asyncio
    
    res = []
    err = []
    
    def target():
        try:
            if sys.platform == 'win32':
                asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
            val = asyncio.run(coro)
            res.append(val)
        except Exception as e:
            err.append(e)
            
    t = threading.Thread(target=target)
    t.start()
    t.join()
    if err:
        raise err[0]
    return res[0]


async def _generate_pdf_bytes(html_content: str) -> bytes:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.set_content(html_content)
        pdf_bytes = await page.pdf(
            format="A4",
            print_background=True,
            margin={"top": "2cm", "bottom": "2cm", "left": "2cm", "right": "2cm"},
            display_header_footer=True,
            header_template="<span></span>",
            footer_template=(
                '<div style="width:100%; text-align:right; font-size:9px; '
                'color:#7f8c8d; padding-right:1.5cm;">'
                'Trang <span class="pageNumber"></span> / <span class="totalPages"></span>'
                '</div>'
            ),
        )
        await browser.close()
    return pdf_bytes


async def export_to_pdf(proposal_data: dict) -> io.BytesIO:
    """Generate PDF using Playwright and Jinja2"""
    template = env.get_template("proposal_template.html")
    html_out = template.render(proposal=proposal_data)
    
    # Run in a separate thread to avoid NotImplementedError on Windows
    pdf_bytes = run_in_new_thread(_generate_pdf_bytes(html_out))
    
    result_file = io.BytesIO(pdf_bytes)
    result_file.seek(0)
    return result_file


def export_to_xlsx(proposal: dict) -> io.BytesIO:
    """Generate XLSX using openpyxl with multiple sheets"""
    wb = openpyxl.Workbook()
    
    # Styles
    title_font = Font(size=14, bold=True, color="2c3e50")
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="34495e")
    bold_font = Font(bold=True)
    wrap_alignment = Alignment(wrap_text=True, vertical="top")

    def add_row(ws, data, font=None, fill=None, alignment=wrap_alignment):
        ws.append(data)
        row = ws[ws.max_row]
        for cell in row:
            if font: cell.font = font
            if fill: cell.fill = fill
            if alignment: cell.alignment = alignment
        return row

    def setup_sheet(title, headers, col_widths):
        ws = wb.create_sheet(title=title)
        # Add a title row
        ws.append([f"KẾ HOẠCH: {proposal.get('title', 'BondAI Proposal').upper()}"])
        ws.cell(row=1, column=1).font = title_font
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
        ws.append([]) # empty row
        
        # Add headers
        add_row(ws, headers, font=header_font, fill=header_fill)
        
        # Set widths
        for i, width in enumerate(col_widths):
            col_letter = openpyxl.utils.get_column_letter(i + 1)
            ws.column_dimensions[col_letter].width = width
            
        return ws

    # 1. Sheet Địa điểm
    ws_venues = setup_sheet("Địa điểm", ["Tên địa điểm", "Lý do đề xuất", "Chi phí dự kiến", "Điểm nổi bật"], [25, 40, 20, 50])
    for venue in proposal.get("recommended_venues", []):
        highlights = "\n".join([f"- {hl}" for hl in venue.get('highlights', [])])
        cost_str = venue.get('price_note') or f"{venue.get('estimated_cost', 0):,.0f} VNĐ"
        add_row(ws_venues, [
            venue.get('venue_name', ''),
            venue.get('why_recommended', ''),
            cost_str,
            highlights
        ])

    # 2. Sheet Lịch trình
    ws_timeline = setup_sheet("Lịch trình", ["Ngày", "Thời gian", "Hoạt động", "Địa điểm", "Thời lượng", "Chi phí dự kiến"], [10, 15, 40, 25, 15, 20])
    for day in proposal.get("schedule", []):
        for item in day.get("timeline", []):
            cost_str = item.get('price_note') or f"{item.get('estimated_cost', 0):,.0f} VNĐ"
            add_row(ws_timeline, [
                f"Ngày {day.get('day')}",
                item.get("time", ""),
                item.get("activity", ""),
                item.get("venue_name", ""),
                f"{item.get('duration_minutes', 0)} phút",
                cost_str
            ])

    # 3. Sheet Hoạt động
    ws_activities = setup_sheet("Hoạt động gợi ý", ["Tên hoạt động", "Mô tả", "Thời lượng", "Phù hợp cho"], [25, 50, 15, 25])
    for act in proposal.get("activity_suggestions", []):
        add_row(ws_activities, [
            act.get("name", ""),
            act.get("description", ""),
            f"{act.get('duration_minutes', 0)} phút",
            act.get('suitable_for', '')
        ])

    # 4. Sheet Dự toán ngân sách
    ws_budget = setup_sheet("Dự toán ngân sách", ["Hạng mục", "Thành tiền"], [30, 25])
    budget = proposal.get("budget_breakdown", {})
    add_row(ws_budget, ["Chi phí thuê địa điểm", f"{budget.get('venue_rental', 0):,.0f} VNĐ"])
    add_row(ws_budget, ["Ăn uống (Catering)", f"{budget.get('catering', 0):,.0f} VNĐ"])
    add_row(ws_budget, ["Hoạt động (Activities)", f"{budget.get('activities', 0):,.0f} VNĐ"])
    add_row(ws_budget, ["Di chuyển (Transportation)", f"{budget.get('transportation', 0):,.0f} VNĐ"])
    add_row(ws_budget, ["Dự phòng (Contingency)", f"{budget.get('contingency', 0):,.0f} VNĐ"])
    add_row(ws_budget, ["TỔNG CỘNG", f"{budget.get('total', 0):,.0f} VNĐ"], font=Font(bold=True, color="e74c3c"))

    # 5. Sheet Checklist
    ws_checklist = setup_sheet("Checklist chuẩn bị", ["Thời điểm", "Đầu việc"], [25, 60])
    for section in proposal.get("checklist", []):
        for task in section.get("tasks", []):
            add_row(ws_checklist, [section.get("timeframe", ""), f"☐ {task}"])

    # 6. Sheet Lưu ý
    ws_tips = setup_sheet("Lưu ý & Kế hoạch", ["Loại", "Nội dung"], [20, 70])
    for tip in proposal.get("tips", []):
        add_row(ws_tips, ["Lưu ý quan trọng", tip])
    for step in proposal.get("next_steps", []):
        add_row(ws_tips, ["Bước tiếp theo", step])

    # Remove default sheet
    if "Sheet" in wb.sheetnames:
        del wb["Sheet"]

    result_file = io.BytesIO()
    wb.save(result_file)
    result_file.seek(0)
    return result_file
