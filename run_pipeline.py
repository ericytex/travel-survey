#!/usr/bin/env python3
"""
Simple script to run the pipeline
"""
import sys
from pathlib import Path

# Add pipeline to path
sys.path.insert(0, str(Path(__file__).parent))

from pipeline.main import main

if __name__ == '__main__':
    main()

