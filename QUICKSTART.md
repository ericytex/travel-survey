# Quick Start Guide

## Local Development

1. **Install dependencies**
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

2. **Run web UI**
```bash
python run_pipeline.py --mode web --port 5000
```

3. **Access dashboard**
Open browser to: http://localhost:5000

4. **Run pipeline via CLI**
```bash
python run_pipeline.py --mode cli --input data/your_file.csv
```

## Production Deployment

1. **Run deployment script**
```bash
sudo bash deployment/deploy.sh
```

2. **Configure environment**
```bash
cd /opt/redcap-pipeline
cp .env.example .env
nano .env  # Add your Box credentials
```

3. **Start service**
```bash
sudo systemctl start pipeline
sudo systemctl enable pipeline
```

4. **Check status**
```bash
sudo systemctl status pipeline
```

5. **View logs**
```bash
sudo journalctl -u pipeline -f
```

## Using the Pipeline

### Via Web UI

1. Go to http://your-server-ip
2. Enter input file path (e.g., `/opt/redcap-pipeline/data/export.csv`)
3. Click "Run Pipeline"
4. Monitor progress in real-time
5. Download output from version history

### Via Command Line

```bash
# Basic usage
python run_pipeline.py --mode cli --input data.csv

# With custom output
python run_pipeline.py --mode cli --input data.csv --output output.dta

# Web server
python run_pipeline.py --mode web --host 0.0.0.0 --port 5000
```

## Configuration

Edit `pipeline/config.py` to customize:

- Data cleaning thresholds
- Transformation rules
- Quality check parameters
- Box upload settings

## Troubleshooting

**Service won't start:**
```bash
sudo journalctl -u pipeline -n 50
sudo systemctl restart pipeline
```

**Web UI not accessible:**
```bash
sudo systemctl status nginx
sudo nginx -t
sudo systemctl restart nginx
```

**Permission errors:**
```bash
sudo chown -R www-data:www-data /opt/redcap-pipeline
sudo chmod -R 755 /opt/redcap-pipeline
```

