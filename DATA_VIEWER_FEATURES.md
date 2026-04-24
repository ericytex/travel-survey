# Data Viewer Features

## Overview

The web UI now includes comprehensive data viewing capabilities for both STATA files and stage outputs.

## Features

### 1. STATA File Viewer

**Location**: Data Viewer section in the navigation menu

**Functionality**:
- Load and view any STATA (.dta) file from the filesystem
- Paginated data display (50 rows per page by default)
- Shows variable labels when available
- Displays data types for each column
- Navigation between pages

**Usage**:
1. Navigate to "Data Viewer" in the menu
2. Enter the path to a .dta file in the input field
3. Click "Load STATA File"
4. Use Previous/Next buttons to navigate pages

### 2. Stage Output Viewer

**Location**: Pipeline Stages section

**Functionality**:
- View data after each stage completes
- Shows stage status, warnings, and errors
- Paginated display
- Displays the current state of the dataframe after the stage

**Usage**:
1. Navigate to "Pipeline Stages" in the menu
2. After a stage completes, click "View Output" button on that stage card
3. The Data Viewer will open showing the output after that stage

**Note**: The output shown represents the state after all completed stages. To see intermediate states, run stages one at a time.

### 3. Version History Integration

**Location**: Version History section

**Functionality**:
- View output files directly from version history
- Click "View" button next to any completed version's output file
- Automatically loads the STATA file in the Data Viewer

## API Endpoints

### View STATA File
```
GET /api/view/stata?file=<path>&page=<page>&per_page=<per_page>
```

Returns:
- Total rows and columns
- Paginated data
- Column names and data types
- Variable labels (if available)

### Get Stage Output
```
GET /api/stage/<stage_number>/output?page=<page>&per_page=<per_page>
```

Returns:
- Stage information (name, status, warnings, errors)
- Total rows and columns
- Paginated data
- Column names and data types
- Output info from the stage

## Data Display

- **Table Format**: Clean, scrollable table with all columns
- **Pagination**: 50 rows per page (configurable via API)
- **Null Handling**: Missing values displayed as empty cells
- **Variable Labels**: Shows descriptive labels when available
- **Responsive**: Works on different screen sizes

## Limitations

1. **Stage Output**: Currently shows the state after all completed stages, not the intermediate state after a specific stage. To see intermediate states, run stages individually.

2. **File Paths**: STATA file paths must be absolute or relative to the server's working directory.

3. **Large Files**: Very large files may take time to load. Consider using pagination.

## Future Enhancements

- Export viewed data to CSV
- Filter and search functionality
- Column sorting
- Save intermediate stage outputs automatically
- Compare outputs between stages

