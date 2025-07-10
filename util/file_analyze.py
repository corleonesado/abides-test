import gzip
import pandas as pd

# Dosyayı aç ve pandas ile oku
ohlc="/home/aibull/aiemu/WORKSPACES/berfin-workspace/abides/data/1m_ohlc/1m_ohlc_2014/20140128_ohlc_1m.bgz.out"
ct="/home/aibull/aiemu/WORKSPACES/berfin-workspace/abides/data/trades/trades_2014/ct_20140128.bgz.out"
synthetic="/home/aibull/aiemu/WORKSPACES/berfin-workspace/abides/data/synthetic_fundamental"
import bz2
import pandas as pd
import pickle
with open(synthetic, 'rb') as f:
    data = pickle.load(f)

print(data)