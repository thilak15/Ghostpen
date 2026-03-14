"""Email client for sending post approval notifications."""

import structlog

from src.config import settings

log = structlog.get_logger()


async def send_approval_email(
    post_id: int,
    category: str,
    topic: str,
    instagram_caption: str,
    devto_title: str,
    devto_body_preview: str = "",
    image_url: str = "",
) -> bool:
    """Send an HTML email with post preview and approve/reject links."""
    if not settings.sendgrid_api_key or not settings.notification_email:
        log.warning("email_not_configured", post_id=post_id)
        return False

    base_url = "http://localhost:8000"
    approve_url = f"{base_url}/api/approve/{post_id}?action=approve"
    reject_url = f"{base_url}/api/approve/{post_id}?action=reject"

    image_html = f'<img src="{image_url}" style="max-width:400px;border-radius:8px;" /><br/>' if image_url else ""

    html_body = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
        <h2 style="color: #1a1a1a; border-bottom: 2px solid #6366f1; padding-bottom: 10px;">
            New Post for Approval
        </h2>
        
        <div style="background: #f8f9fa; border-radius: 8px; padding: 16px; margin: 16px 0;">
            <p><strong>Category:</strong> {category.replace('_', ' ').title()}</p>
            <p><strong>Topic:</strong> {topic}</p>
            <p><strong>Post ID:</strong> #{post_id}</p>
        </div>

        {image_html}

        <h3 style="color: #374151;">Instagram Caption</h3>
        <div style="background: #fefefe; border: 1px solid #e5e7eb; border-radius: 8px; padding: 16px; white-space: pre-wrap;">
{instagram_caption[:800]}{'...' if len(instagram_caption) > 800 else ''}
        </div>

        <h3 style="color: #374151;">Dev.to Article</h3>
        <p><strong>Title:</strong> {devto_title}</p>
        <div style="background: #fefefe; border: 1px solid #e5e7eb; border-radius: 8px; padding: 16px;">
            {devto_body_preview[:500]}{'...' if len(devto_body_preview) > 500 else ''}
        </div>

        <div style="margin-top: 24px; text-align: center;">
            <a href="{approve_url}" style="display: inline-block; background: #22c55e; color: white; padding: 12px 32px; border-radius: 8px; text-decoration: none; font-weight: 600; margin: 0 8px;">
                ✅ Approve
            </a>
            <a href="{reject_url}" style="display: inline-block; background: #ef4444; color: white; padding: 12px 32px; border-radius: 8px; text-decoration: none; font-weight: 600; margin: 0 8px;">
                ❌ Reject
            </a>
        </div>

        <p style="color: #9ca3af; font-size: 12px; margin-top: 24px; text-align: center;">
            Or review all posts at <a href="{base_url}/dashboard">{base_url}/dashboard</a>
        </p>
    </div>
    """

    try:
        from sendgrid import SendGridAPIClient
        from sendgrid.helpers.mail import Mail, Email, Content

        message = Mail(
            from_email=Email("noreply@social-ai-poster.com", "Social AI Poster"),
            to_emails=settings.notification_email,
            subject=f"[Approval Needed] {category.replace('_', ' ').title()}: {topic[:60]}",
            html_content=Content("text/html", html_body),
        )

        sg = SendGridAPIClient(settings.sendgrid_api_key)
        response = sg.send(message)
        log.info("approval_email_sent", post_id=post_id, status_code=response.status_code)
        return response.status_code in (200, 201, 202)

    except ImportError:
        log.warning("sendgrid_not_installed")
        return False
    except Exception as e:
        log.error("email_send_failed", error=str(e), post_id=post_id)
        return False
