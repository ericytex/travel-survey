
import pandas as pd
from pathlib import Path
from pipeline.pipeline import Pipeline

pipeline = Pipeline()
# Simulate a run or just check metadata structure
print("Metadata structure:")
print(pipeline.metadata.keys())

# Let's see if we can find any .do file to parse
do_files = list(Path("data").glob("*.do"))
if do_files:
    from pipeline.redcap_parser import REDCapDoFileParser
    parser = REDCapDoFileParser(do_files[0])
    meta = parser.parse()
    print("\nParsed metadata keys:", meta.keys())
    print("\nSample value labels:", list(meta['value_labels'].keys())[:5])
    for var in list(meta['value_labels'].keys())[:5]:
        print(f"  {var}: {meta['value_labels'][var]}")
