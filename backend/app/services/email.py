import logging
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

logger = logging.getLogger(__name__)

# Mock email sender since we don't have SMTP configured in settings yet.
# In a real environment, you'd pull SMTP_HOST, SMTP_PORT, etc. from settings.
def send_invitation_email(to_email: str, inviter_name: str, proposal_link: str):
    """
    Send an invitation email to a co-editor.
    Currently mocks the sending by logging it.
    """
    subject = f"Lời mời đồng biên tập kế hoạch từ {inviter_name}"
    body = f"""
    Xin chào,

    {inviter_name} đã mời bạn tham gia đồng biên tập một kế hoạch sự kiện trên Bonding.

    Bạn có thể truy cập vào kế hoạch thông qua đường link sau:
    {proposal_link}

    Lưu ý: Nếu bạn chưa có tài khoản Bonding, bạn có thể xem kế hoạch. Để tham gia chỉnh sửa, vui lòng đăng nhập hoặc tạo tài khoản mới với email {to_email}.

    Trân trọng,
    """
    
    # Mocking the send
    logger.info("========== MOCK EMAIL SENT ==========")
    logger.info(f"To: {to_email}")
    logger.info(f"Subject: {subject}")
    logger.info(f"Body: {body}")
    logger.info("=====================================")
    
    # If real SMTP was configured:
    # msg = MIMEMultipart()
    # msg["From"] = "noreply@bondai.vn"
    # msg["To"] = to_email
    # msg["Subject"] = subject
    # msg.attach(MIMEText(body, "plain"))
    # try:
    #     server = smtplib.SMTP("smtp.example.com", 587)
    #     server.starttls()
    #     server.login("user", "pass")
    #     server.sendmail("noreply@bondai.vn", to_email, msg.as_string())
    #     server.quit()
    # except Exception as e:
    #     logger.error(f"Failed to send email: {e}")
