#!/bin/bash
# Deployment script for REDCap Data Pipeline

set -e

echo "=== REDCap Data Pipeline Deployment ==="

# Configuration
APP_DIR="/opt/redcap-pipeline"
SERVICE_USER="www-data"
PYTHON_VERSION="python3"

# Check if running as root
if [ "$EUID" -ne 0 ]; then 
    echo "Please run as root (use sudo)"
    exit 1
fi

# Create application directory
echo "Creating application directory..."
mkdir -p $APP_DIR
mkdir -p $APP_DIR/{data,output,logs,metadata}

# Copy application files
echo "Copying application files..."
cp -r pipeline $APP_DIR/
cp -r templates $APP_DIR/
cp -r static $APP_DIR/ 2>/dev/null || mkdir -p $APP_DIR/static
cp requirements.txt $APP_DIR/
cp *.py $APP_DIR/ 2>/dev/null || true

# Create virtual environment
echo "Setting up Python virtual environment..."
cd $APP_DIR
$PYTHON_VERSION -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

# Set permissions
echo "Setting permissions..."
chown -R $SERVICE_USER:$SERVICE_USER $APP_DIR
chmod -R 755 $APP_DIR
chmod -R 775 $APP_DIR/{data,output,logs,metadata}

# Install systemd service
echo "Installing systemd service..."
cp deployment/pipeline.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable pipeline.service

# Install nginx configuration
echo "Installing nginx configuration..."
if [ -f /etc/nginx/sites-available/redcap-pipeline ]; then
    echo "Nginx config already exists. Backing up..."
    mv /etc/nginx/sites-available/redcap-pipeline /etc/nginx/sites-available/redcap-pipeline.backup
fi
cp deployment/nginx.conf /etc/nginx/sites-available/redcap-pipeline
ln -sf /etc/nginx/sites-available/redcap-pipeline /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx

# Create environment file template
echo "Creating environment file template..."
cat > $APP_DIR/.env.example << EOF
# Box Storage Configuration
BOX_CLIENT_ID=your_client_id
BOX_CLIENT_SECRET=your_client_secret
BOX_ACCESS_TOKEN=your_access_token
BOX_FOLDER_ID=your_folder_id

# Flask Configuration
FLASK_SECRET_KEY=$(openssl rand -hex 32)
EOF

echo ""
echo "=== Deployment Complete ==="
echo ""
echo "Next steps:"
echo "1. Configure environment variables in $APP_DIR/.env"
echo "2. Copy .env.example to .env and fill in values"
echo "3. Start the service: systemctl start pipeline"
echo "4. Check status: systemctl status pipeline"
echo "5. View logs: journalctl -u pipeline -f"
echo "6. Access web UI at: http://your-server-ip"

