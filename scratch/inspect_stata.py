import pandas as pd
from pandas.io.stata import StataReader

input_file = "IMMRSEUG/Immrse_Travel_Survey_data/uploads/IMMRSE_TravelSurvey_08_01_2026.dta"

with StataReader(input_file) as reader:
    print("Attributes of StataReader:")
    print(dir(reader))
