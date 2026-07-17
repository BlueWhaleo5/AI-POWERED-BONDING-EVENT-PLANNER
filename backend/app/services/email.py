"""
Email service for BondAI.
Sends transactional emails via SMTP (Gmail App Password or other provider).
"""
import logging
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def _send_smtp(to_email: str, subject: str, html_body: str) -> None:
    """Low-level send via SMTP. Raises on failure."""
    settings = get_settings()

    if not settings.SMTP_USER or not settings.SMTP_PASSWORD:
        logger.warning("SMTP not configured — email skipped (set SMTP_USER / SMTP_PASSWORD in .env)")
        logger.info(f"[SKIPPED EMAIL] To={to_email} | Subject={subject}")
        return

    from_addr = f"{settings.SMTP_FROM_NAME} <{settings.SMTP_FROM_EMAIL or settings.SMTP_USER}>"

    msg = MIMEMultipart("alternative")
    msg["From"] = from_addr
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    try:
        if settings.SMTP_SECURE:
            # Port 465 — direct SSL
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, context=context) as server:
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                server.sendmail(settings.SMTP_USER, to_email, msg.as_string())
        else:
            # Port 587 — STARTTLS
            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT) as server:
                server.ehlo()
                server.starttls()
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                server.sendmail(settings.SMTP_USER, to_email, msg.as_string())

        logger.info(f"Email sent successfully to {to_email} | Subject: {subject}")
    except Exception as e:
        logger.error(f"Failed to send email to {to_email}: {e}")
        raise


def send_invitation_email(to_email: str, inviter_name: str, proposal_link: str) -> None:
    """
    Send a co-editor invitation email.
    The link takes the recipient directly to the plan draft page.
    """
    settings = get_settings()
    subject = f"[Bonding] {inviter_name} đã mời bạn cùng chỉnh sửa kế hoạch sự kiện"

    html_body = f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{subject}</title>
</head>
<body style="margin:0;padding:0;background:#f4f6f9;font-family:'Segoe UI',Arial,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#f4f6f9;padding:40px 0;">
    <tr>
      <td align="center">
        <table width="600" cellpadding="0" cellspacing="0" style="background:#ffffff;border-radius:12px;overflow:hidden;box-shadow:0 4px 24px rgba(0,0,0,0.08);">

          <!-- Header -->
          <tr>
            <td style="background:linear-gradient(135deg,#6366f1 0%,#8b5cf6 100%);padding:36px 40px 32px;text-align:center;">
              <h1 style="margin:0;color:#ffffff;font-size:28px;font-weight:700;letter-spacing:-0.5px;">🎉 Bonding</h1>
              <p style="margin:8px 0 0;color:rgba(255,255,255,0.85);font-size:14px;">Bonding Event Planner</p>
            </td>
          </tr>

          <!-- Body -->
          <tr>
            <td style="padding:40px 40px 32px;">
              <h2 style="margin:0 0 16px;color:#1e293b;font-size:22px;font-weight:600;">Bạn được mời đồng biên tập kế hoạch!</h2>
              <p style="margin:0 0 12px;color:#475569;font-size:15px;line-height:1.7;">
                Xin chào,
              </p>
              <p style="margin:0 0 24px;color:#475569;font-size:15px;line-height:1.7;">
                <strong style="color:#1e293b;">{inviter_name}</strong> đã mời bạn trở thành <strong>Đồng biên tập</strong> cho một kế hoạch sự kiện của họ trên <strong>Bonding</strong>.
                Bạn sẽ có thể cùng nhau xem và chỉnh sửa kế hoạch, sắp xếp lịch trình và chuẩn bị hoàn hảo cho sự kiện.
              </p>

              <!-- CTA Button -->
              <table cellpadding="0" cellspacing="0" style="margin:0 auto 32px;">
                <tr>
                  <td style="border-radius:10px;background:linear-gradient(135deg,#6366f1 0%,#8b5cf6 100%);">
                    <a href="{proposal_link}" target="_blank"
                       style="display:inline-block;padding:14px 36px;color:#ffffff;font-size:16px;font-weight:600;text-decoration:none;border-radius:10px;letter-spacing:0.3px;">
                      📋 Mở Kế Hoạch Ngay
                    </a>
                  </td>
                </tr>
              </table>

              <p style="margin:0 0 8px;color:#94a3b8;font-size:13px;text-align:center;">Hoặc sao chép đường link sau vào trình duyệt:</p>
              <p style="margin:0 0 24px;text-align:center;">
                <a href="{proposal_link}" style="color:#6366f1;font-size:13px;word-break:break-all;">{proposal_link}</a>
              </p>

              <hr style="border:none;border-top:1px solid #e2e8f0;margin:24px 0;" />
              <p style="margin:0;color:#94a3b8;font-size:13px;line-height:1.6;">
                💡 <strong>Lưu ý:</strong> Nếu bạn chưa có tài khoản Bonding, vui lòng <strong>đăng ký</strong> hoặc <strong>đăng nhập</strong> 
                với địa chỉ email <strong>{to_email}</strong> để có quyền chỉnh sửa kế hoạch.
              </p>
            </td>
          </tr>

          <!-- Footer -->
          <tr>
            <td style="background:#f8fafc;padding:20px 40px;border-top:1px solid #e2e8f0;text-align:center;">
              <p style="margin:0;color:#94a3b8;font-size:12px;">
                Email này được gửi từ <strong>BondAI</strong> vì bạn được đề cử làm đồng biên tập.<br/>
                Nếu bạn không biết về lời mời này, vui lòng bỏ qua email này.
              </p>
            </td>
          </tr>

        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    _send_smtp(to_email, subject, html_body)
