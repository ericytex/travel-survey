import pandas as pd
import os
from datetime import datetime
import glob

# Configuration
INPUT_DIR = "zsource"
OUTPUT_DIR = "working folder"

def convert_all_stata_files():
    # Ensure output directory exists
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    # Find all .dta files in the input directory
    dta_files = glob.glob(os.path.join(INPUT_DIR, "*.dta"))
    
    if not dta_files:
        print(f"No .dta files found in {INPUT_DIR}")
        return

    print(f"Found {len(dta_files)} files to convert.")
    
    for input_file in dta_files:
        file_basename = os.path.basename(input_file)
        file_name_no_ext = os.path.splitext(file_basename)[0]
        
        output_csv = os.path.join(OUTPUT_DIR, f"{file_name_no_ext}.csv")
        output_excel = os.path.join(OUTPUT_DIR, f"{file_name_no_ext}.xlsx")
        
        print(f"\n--- Processing: {file_basename} ---")
        
        try:
            # Read the file
            # convert_categoricals=True uses value labels
            df = pd.read_stata(input_file, convert_categoricals=True)
            print(f"Successfully loaded {len(df)} rows and {len(df.columns)} columns.")

            # Date/Time Conversion Logic (%tC format detection)
            stata_epoch = datetime(1960, 1, 1)
            converted_count = 0
            
            for col in df.select_dtypes(include=['number']).columns:
                if df[col].dropna().empty:
                    continue
                
                mean_val = df[col].mean()
                # Stata clock values for the 21st century are > 1 trillion (milliseconds)
                if mean_val > 1_000_000_000_000 and mean_val < 5_000_000_000_000:
                    try:
                        df[col] = pd.to_datetime(df[col], unit='ms', origin=stata_epoch)
                        converted_count += 1
                        print(f"  Detected and converted clock column: {col}")
                    except:
                        pass
                # Stata date values for the 21st century are between 14,000 and 40,000 (days)
                elif 10_000 < mean_val < 50_000:
                    try:
                        df[col] = pd.to_datetime(df[col], unit='D', origin=stata_epoch)
                        converted_count += 1
                        print(f"  Detected and converted date column: {col}")
                    except:
                        pass
            
            if converted_count > 0:
                print(f"  Successfully converted {converted_count} date/time columns.")

            # Save to CSV
            df.to_csv(output_csv, index=False)
            print(f"  Saved CSV: {output_csv}")
            
            # Save to Excel
            try:
                df.to_excel(output_excel, index=False, engine='openpyxl')
                print(f"  Saved Excel: {output_excel}")
            except Exception as e:
                print(f"  Warning: Could not save Excel for {file_basename}: {e}")

        except Exception as e:
            print(f"  ERROR processing {file_basename}: {e}")

    print("\nBatch conversion complete!")

if __name__ == "__main__":
    convert_all_stata_files()
