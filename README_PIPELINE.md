# REDCap Data Pipeline

A production-ready data cleaning and transformation pipeline for REDCap exports with version control, web UI, and Box storage integration.

## Features

- **5-Stage Pipeline**: Ingestion → Cleaning → Transformation → Quality Checks → Box Upload
- **Version Control**: Automatic versioning with cumulative tracking
- **Web UI**: Beautiful dashboard for monitoring pipeline runs
- **Multiple Input Formats**: Supports CSV and Stata (.dta) files
- **Production Ready**: Systemd service, nginx configuration, logging
- **Box Integration**: Automatic upload to Box storage

## Architecture

```
┌─────────────┐
│  Input File │ (CSV or Stata)
│  (REDCap)   │
└──────┬──────┘
       │
       ▼
┌─────────────────────────────────────┐
│  Stage 1: Ingestion & Validation    │
│  - Load data                        │
│  - Validate structure               │
│  - Check integrity                  │
└──────────────┬──────────────────────┘
               │
               ▼
┌─────────────────────────────────────┐
│  Stage 2: Data Cleaning             │
│  - Remove duplicates                │
│  - Handle missing values            │
│  - Detect outliers                  │
│  - Standardize text                 │
└──────────────┬──────────────────────┘
               │
               ▼
┌─────────────────────────────────────┐
│  Stage 3: Transformation            │
│  - Convert data types               │
│  - Standardize variable names        │
│  - Create derived variables         │
│  - Apply value labels               │
└──────────────┬──────────────────────┘
               │
               ▼
┌─────────────────────────────────────┐
│  Stage 4: Quality Checks            │
│  - Completeness checks               │
│  - Consistency validation           │
│  - Range validation                 │
│  - Generate quality report          │
└──────────────┬──────────────────────┘
               │
               ▼
┌─────────────────────────────────────┐
│  Stage 5: Box Upload                │
│  - Authenticate with Box            │
│  - Upload to Box folder             │
│  - Verify upload                    │
└──────────────┬──────────────────────┘
               │
               ▼
┌─────────────┐
│ Output File │ (Stata .dta)
│ + Metadata  │
└─────────────┘
```

## Installation

### Prerequisites

- Python 3.8+
- Linux server (Ubuntu/Debian recommended)
- Nginx (for web server)
- Box API credentials (optional, for upload)

### Quick Start

1. **Clone/Download the project**
```bash
cd /opt
git clone <repository-url> redcap-pipeline
cd redcap-pipeline
```

2. **Run deployment script**
```bash
sudo bash deployment/deploy.sh
```

3. **Configure environment variables**
```bash
cd /opt/redcap-pipeline
cp .env.example .env
nano .env  # Edit with your Box credentials
```

4. **Start the service**
```bash
sudo systemctl start pipeline
sudo systemctl status pipeline
```

5. **Access web UI**
Open browser to `http://your-server-ip`

## Usage

### Web UI

1. Navigate to the web dashboard
2. Enter input file path (CSV or Stata)
3. Optionally specify output file path
4. Click "Run Pipeline"
5. Monitor stages in real-time
6. Download output files from version history

### Command Line

```bash
# Activate virtual environment
source venv/bin/activate

# Run pipeline
python -m pipeline.main --mode cli --input /path/to/data.csv --output /path/to/output.dta

# Start web server
python -m pipeline.main --mode web --host 0.0.0.0 --port 5000
```

## Configuration

### Pipeline Settings

Edit `pipeline/config.py` to customize:

- **Data Cleaning**: Missing value thresholds, outlier detection
- **Transformation**: Variable naming, data type conversion
- **Quality Checks**: Validation rules, completeness checks
- **Box Upload**: API credentials, folder paths

### Environment Variables

Create `.env` file with:

```bash
BOX_CLIENT_ID=your_client_id
BOX_CLIENT_SECRET=your_client_secret
BOX_ACCESS_TOKEN=your_access_token
BOX_FOLDER_ID=your_folder_id
FLASK_SECRET_KEY=your_secret_key
```

## Version Control

Each pipeline run creates a unique version:

- **Version ID Format**: `v{timestamp}_{run_id}`
- **Metadata Tracking**: JSON files in `metadata/` directory
- **Cumulative Updates**: Option to merge with previous versions
- **Version History**: Tracked in `metadata/versions.json`

### Version Structure

```json
{
  "version_id": "v20260108_143022_abc12345",
  "timestamp": "20260108_143022",
  "run_id": "abc12345-...",
  "input_file": "/path/to/input.csv",
  "output_file": "/path/to/output.dta",
  "status": "completed",
  "stages": {
    "Stage 1: Ingestion": {...},
    "Stage 2: Cleaning": {...},
    ...
  },
  "previous_version": "v20260108_120000_xyz67890"
}
```

## Pipeline Stages

### Stage 1: Ingestion & Validation

- Loads CSV or Stata file
- Validates file integrity
- Checks basic structure
- Identifies data types
- Creates initial metadata

### Stage 2: Data Cleaning

- Removes duplicate records
- Handles missing values (drops columns >50% missing by default)
- Detects and flags outliers (IQR method)
- Standardizes text fields
- Normalizes date formats

### Stage 3: Transformation

- Converts data types (numeric, dates, categories)
- Standardizes variable names (Stata-compatible, max 32 chars)
- Creates derived variables (e.g., age in months)
- Applies value labels for categorical variables
- Handles checkbox variables

### Stage 4: Quality Checks

- Completeness analysis (missing value patterns)
- Consistency checks (logical relationships)
- Range validation (numeric/date ranges)
- Generates quality report with flags

### Stage 5: Box Upload

- Authenticates with Box API
- Uploads output file to specified folder
- Verifies upload success
- Stores Box file ID and URL in metadata

## Web UI Features

- **Real-time Monitoring**: Watch pipeline progress
- **Stage Status**: Visual indicators for each stage
- **Version History**: Browse and download previous runs
- **Metrics Dashboard**: Success rates, run statistics
- **Error Reporting**: Detailed error and warning messages
- **File Downloads**: Direct download links for outputs

## API Endpoints

- `GET /` - Dashboard
- `GET /api/status` - Current pipeline status
- `POST /api/run` - Start pipeline run
- `GET /api/versions` - Version history
- `GET /api/version/<version_id>` - Version details
- `GET /api/download/<version_id>` - Download output file
- `GET /api/logs` - Recent logs

## Logging

Logs are stored in `logs/pipeline.log`:

- Pipeline execution logs
- Stage status updates
- Error messages
- Warning messages

View logs:
```bash
tail -f logs/pipeline.log
journalctl -u pipeline -f  # Systemd logs
```

## Troubleshooting

### Service won't start

```bash
# Check service status
sudo systemctl status pipeline

# View logs
sudo journalctl -u pipeline -n 50

# Check permissions
ls -la /opt/redcap-pipeline
```

### Box upload fails

- Verify Box credentials in `.env`
- Check Box API access token is valid
- Ensure folder ID is correct
- Check network connectivity

### Web UI not accessible

- Verify nginx is running: `sudo systemctl status nginx`
- Check nginx config: `sudo nginx -t`
- Check firewall: `sudo ufw status`
- Verify service is running: `sudo systemctl status pipeline`

## Development

### Project Structure

```
redcap-pipeline/
├── pipeline/
│   ├── __init__.py
│   ├── config.py          # Configuration
│   ├── versioning.py      # Version management
│   ├── stages.py          # Pipeline stages
│   ├── pipeline.py        # Main orchestrator
│   ├── web_ui.py          # Flask web UI
│   └── main.py            # Entry point
├── templates/
│   └── dashboard.html     # Web UI template
├── deployment/
│   ├── pipeline.service   # Systemd service
│   ├── nginx.conf         # Nginx config
│   └── deploy.sh          # Deployment script
├── data/                  # Input files
├── output/                # Output files
├── logs/                  # Log files
├── metadata/              # Version metadata
└── requirements.txt       # Python dependencies
```

### Running Tests

```bash
# Activate virtual environment
source venv/bin/activate

# Run pipeline with test data
python -m pipeline.main --mode cli --input test_data.csv
```

## Security Considerations

- Change `FLASK_SECRET_KEY` in production
- Use HTTPS in production (configure SSL in nginx)
- Restrict file system access
- Use environment variables for secrets
- Implement authentication for web UI (future enhancement)

## License

[Your License Here]

## Support

For issues and questions, please contact [your contact information]

