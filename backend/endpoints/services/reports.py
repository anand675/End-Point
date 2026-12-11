import datetime
from io import BytesIO

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from endpoints.access import visible_history, visible_records, visible_websites
from endpoints.models import DailyChecklistRecord, MonitoringHistory, Website


def _build_report_dataset(report_type: str, target_date: datetime.date | None = None, website_id: int | None = None, user=None):
    today = target_date or timezone.localdate()

    if report_type == 'daily':
        title = f'Daily Endpoint Status Report ({today.isoformat()})'
        headers = ['S.No', 'Application Name', 'Endpoint URL', 'Environment', 'Status', 'HTTP Code', 'Response (ms)', 'Notes', 'Checked By']
        records_by_site = {
            r.website_id: r
            for r in visible_records(user).filter(check_date=today).select_related('website', 'checked_by')
        }
        rows = []
        for w in visible_websites(user).order_by('serial_number'):
            rec = records_by_site.get(w.id)
            if rec:
                rows.append([
                    w.serial_number,
                    w.application_name,
                    w.endpoint_url,
                    w.get_environment_display(),
                    rec.get_status_display(),
                    rec.http_status_code or '-',
                    rec.response_time_ms if rec.response_time_ms is not None else '-',
                    rec.notes or '-',
                    rec.checked_by.username if rec.checked_by else 'Auto Monitor',
                ])
            else:
                rows.append([
                    w.serial_number,
                    w.application_name,
                    w.endpoint_url,
                    w.get_environment_display(),
                    'Not Checked',
                    '-',
                    '-',
                    '-',
                    '-',
                ])
        return title, headers, rows

    if report_type in ('weekly', 'monthly'):
        days = 7 if report_type == 'weekly' else 30
        start_date = today - datetime.timedelta(days=days - 1)
        title = f'{"Weekly" if days == 7 else "Monthly"} Endpoint Status Report ({start_date.isoformat()} to {today.isoformat()})'
        headers = ['Date', 'S.No', 'Application Name', 'Endpoint URL', 'Status', 'HTTP Code', 'Response (ms)', 'Notes', 'Checked By']
        qs = visible_records(user).filter(
            check_date__gte=start_date, check_date__lte=today
        ).select_related('website', 'checked_by').order_by('-check_date', 'website__serial_number')
        rows = [
            [
                r.check_date.isoformat(),
                r.website.serial_number,
                r.website.application_name,
                r.website.endpoint_url,
                r.get_status_display(),
                r.http_status_code or '-',
                r.response_time_ms if r.response_time_ms is not None else '-',
                r.notes or '-',
                r.checked_by.username if r.checked_by else 'Auto Monitor',
            ]
            for r in qs
        ]
        return title, headers, rows

    if report_type in ('working', 'failed', 'maintenance'):
        status_map = {
            'working': (Website.Status.WORKING, 'Working Websites Report'),
            'failed': (Website.Status.NOT_WORKING, 'Failed / Not Working Websites Report'),
            'maintenance': (Website.Status.UNDER_MAINTENANCE, 'Websites Under Maintenance Report'),
        }
        status_val, title = status_map[report_type]
        headers = ['S.No', 'Application Name', 'Endpoint URL', 'Environment', 'Server', 'Status', 'HTTP Code', 'Response (ms)', 'Last Checked', 'Notes']
        qs = visible_websites(user).filter(current_status=status_val).order_by('serial_number')
        rows = [
            [
                w.serial_number,
                w.application_name,
                w.endpoint_url,
                w.get_environment_display(),
                w.server_name or str(w.server_ip or '-'),
                w.get_current_status_display(),
                w.last_response_code or '-',
                w.last_response_time_ms if w.last_response_time_ms is not None else '-',
                timezone.localtime(w.last_checked_at).strftime('%Y-%m-%d %H:%M') if w.last_checked_at else 'Never',
                w.notes or w.last_error_message or '-',
            ]
            for w in qs
        ]
        return title, headers, rows

    if report_type == 'history':
        qs = visible_history(user).select_related('website', 'checked_by').order_by('-checked_at')
        title = 'Application Monitoring History Report'
        if website_id:
            site = visible_websites(user).filter(pk=website_id).first()
            if site:
                title = f'Monitoring History - {site.application_name}'
                qs = qs.filter(website=site)
        qs = qs[:1000]
        headers = ['Timestamp', 'Application Name', 'Status', 'HTTP Code', 'Response (ms)', 'Source', 'Checked By', 'Notes']
        rows = [
            [
                timezone.localtime(h.checked_at).strftime('%Y-%m-%d %H:%M:%S'),
                h.website.application_name,
                h.get_status_display(),
                h.http_status_code or '-',
                h.response_time_ms if h.response_time_ms is not None else '-',
                h.get_check_source_display(),
                h.checked_by.username if h.checked_by else 'Auto Monitor',
                h.notes or h.error_message or '-',
            ]
            for h in qs
        ]
        return title, headers, rows

    raise ValueError(f'Unsupported report type: {report_type}')


def generate_excel_report(report_type: str, target_date: datetime.date | None = None, website_id: int | None = None, user=None) -> tuple[bytes, str]:
    title, headers, rows = _build_report_dataset(report_type, target_date, website_id, user)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Report'

    # Title row
    ws.append([title])
    ws['A1'].font = Font(size=14, bold=True, color='1E293B')
    ws.append([f'Generated: {timezone.localtime(timezone.now()).strftime("%Y-%m-%d %H:%M:%S")}'])
    ws.append([])

    # Header row
    ws.append(headers)
    header_row_idx = 4
    header_fill = PatternFill(start_color='1E3A8A', end_color='1E3A8A', fill_type='solid')
    header_font = Font(bold=True, color='FFFFFF')
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=header_row_idx, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='left', vertical='center')

    for row in rows:
        ws.append([str(v) if v is not None else '' for v in row])

    # Auto-fit column widths reasonably
    for col in ws.columns:
        max_len = 12
        col_letter = col[0].column_letter
        for cell in col[3:]:
            val_len = len(str(cell.value or ''))
            if val_len > max_len:
                max_len = min(val_len, 45)
        ws.column_dimensions[col_letter].width = max_len + 3

    buf = BytesIO()
    wb.save(buf)
    filename = f'bizentrix_{report_type}_report_{timezone.localdate().isoformat()}.xlsx'
    return buf.getvalue(), filename


def generate_pdf_report(report_type: str, target_date: datetime.date | None = None, website_id: int | None = None, user=None) -> tuple[bytes, str]:
    title, headers, rows = _build_report_dataset(report_type, target_date, website_id, user)
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        rightMargin=24,
        leftMargin=24,
        topMargin=24,
        bottomMargin=24,
    )
    styles = getSampleStyleSheet()
    elements = [
        Paragraph(f'<b>Bizentrix Endpoint Manager</b> - {title}', styles['Title']),
        Paragraph(
            f'Generated on {timezone.localtime(timezone.now()).strftime("%Y-%m-%d %H:%M:%S")}',
            styles['Normal'],
        ),
        Spacer(1, 12),
    ]

    table_data = [headers] + [[str(c)[:60] for c in row] for row in rows]
    if len(table_data) == 1:
        table_data.append(['No records found'] + [''] * (len(headers) - 1))

    table = Table(table_data, repeatRows=1)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1E3A8A')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 8),
        ('FONTSIZE', (0, 1), (-1, -1), 7.5),
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#CBD5E1')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F8FAFC')]),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    elements.append(table)
    doc.build(elements)

    filename = f'bizentrix_{report_type}_report_{timezone.localdate().isoformat()}.pdf'
    return buf.getvalue(), filename
