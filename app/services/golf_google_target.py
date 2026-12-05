"""Development selector; production default remains unchanged."""
import os
DEV_ORIGIN = 'https://golf-coach-pr31-r2-dev.onrender.com'
PROD_ORIGIN = 'https://www.busterball.com'
def google_app():
    app = os.getenv('GOLF_GOOGLE_APP', 'golf')
    origin = os.getenv('GOLF_PUBLIC_URL', PROD_ORIGIN).rstrip('/')
    if app == 'golf' and origin == PROD_ORIGIN:
        return app
    if (app == 'golf_dev' and origin == DEV_ORIGIN
            and os.getenv('RENDER_SERVICE_ID') == 'srv-dc9433navr4c73c0gpog'):
        return app
    return None
