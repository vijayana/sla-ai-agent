import pandas as pd
from sqlalchemy import create_engine

df = pd.read_excel('sla_service_records_300.xlsx', sheet_name='SLA Records')
df.columns = [c.lower().replace(' ', '_').replace('(', '').replace(')', '').replace('-','_') for c in df.columns]
print(df.columns.tolist())
engine = create_engine('sqlite:///itsm.db')
df.to_sql('tickets', engine, if_exists='replace', index=False)
print(f"Done! Created itsm.db with {len(df)} tickets") 
