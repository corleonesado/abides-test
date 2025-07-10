import pickle
import os.path
from datetime import datetime
import pandas as pd
#from joblib import Memory

from agent.TradingAgent import TradingAgent
from util.order.LimitOrder import LimitOrder
from util.util import log_print


class MarketReplayAgent(TradingAgent):

    def __init__(self, id, name, type, symbol, date, start_time, end_time,
                 orders_file_path, processed_orders_folder_path,
                 starting_cash, log_orders=False, random_state=None):
        super().__init__(id, name, type, starting_cash=starting_cash, log_orders=log_orders, random_state=random_state)
        self.symbol = symbol
        self.date = date
        self.log_orders = log_orders
        self.executed_trades = dict()
        self.state = 'AWAITING_WAKEUP'

        self.historical_orders = L3OrdersProcessor(self.symbol,
                                                   self.date, start_time, end_time,
                                                   orders_file_path, processed_orders_folder_path)
        print(self.historical_orders)
        
        self.wakeup_times = self.historical_orders.wakeup_times

    def wakeup(self, currentTime):
        super().wakeup(currentTime)
        if not self.mkt_open or not self.mkt_close:
            return
        try:
            print("WAK", self.wakeup_times[0])
            self.setWakeup(self.wakeup_times[0])
            print("Mold length",len(self.historical_orders.orders_dict[self.wakeup_times[0]] ),self.historical_orders.orders_dict[self.wakeup_times[0]] )
            self.placeOrder(currentTime, self.historical_orders.orders_dict[self.wakeup_times[0]])
            self.wakeup_times.pop(0)

            #print("Market replay brings this message:",self.historical_orders.orders_dict[currentTime])
        except IndexError:
            log_print(f"Market Replay Agent submitted all orders - last order @ {currentTime}")

    def receiveMessage(self, currentTime, msg):
        super().receiveMessage(currentTime, msg)
        print("MSFT stocks", self.getHoldings("MSFT"))
        if msg.body['msg'] == 'ORDER_EXECUTED':
            order = msg.body['order']
            print("MARK", order)
            self.executed_trades[currentTime] = [order.fill_price, order.quantity]
            self.last_trade[self.symbol] = order.fill_price

    def placeOrder(self, currentTime, order):
        print("PLACE ORDER", order)
        if len(order) == 1:
            #print("ALL", self.orders,  "\n")
            order = order[0]
            order_id = order['ORDER_ID']
            existing_order = self.orders.get(order_id)
            print("SANIRIM YOK", existing_order)
            #if not existing_order and order['SIZE'] > 0:
            if order['SIZE'] > 0:
                print("placeLimit order, ", order, "\n\n")
                self.placeLimitOrder(self.symbol, order['SIZE'], order['BUY_SELL_FLAG'] == 'BUY', order['PRICE'],
                                     order_id=order_id)
            elif existing_order and order['SIZE'] == 0:
                print("cancelOrder order, ", order)

                self.cancelOrder(existing_order)
            #elif existing_order:
            #    print("modifyOrder order, ", order)

            #    self.modifyOrder(existing_order, LimitOrder(self.id, currentTime, self.symbol, order['SIZE'],
            #                                                order['BUY_SELL_FLAG'] == 'BUY', order['PRICE'],
            #                                                order_id=order_id))
        else:
            for ind_order in order:
                self.placeOrder(currentTime, order=[ind_order])

    def getWakeFrequency(self):
        log_print(f"Market Replay Agent first wake up: {self.historical_orders.first_wakeup}")
        return self.historical_orders.first_wakeup - self.mkt_open


#mem = Memory(cachedir='./cache', verbose=0)


class L3OrdersProcessor:
    COLUMNS = ['TIMESTAMP', 'ORDER_ID', 'PRICE', 'SIZE', 'BUY_SELL_FLAG']
    DIRECTION = {0: 'BUY', 1: 'SELL'}

    # Class for reading historical exchange orders stream
    def __init__(self, symbol, date, start_time, end_time, orders_file_path, processed_orders_folder_path):
        self.symbol = symbol
        self.date = date
        self.start_time = start_time
        self.end_time = end_time
        self.orders_file_path = orders_file_path
        self.processed_orders_folder_path = processed_orders_folder_path

        self.orders_dict = self.processOrders()
        
        self.wakeup_times = [*self.orders_dict]
        
        self.first_wakeup = self.wakeup_times[0]
        

    def processOrders(self):
        """
        def convertDate(date_str):
            try:
                    print("datestr ne ki bu ", type(date_str))
                    parsed_date = datetime.strptime(date_str, '%Y-%m-%d %H:%M:%S.%f')
                    # Daha sonra hedef formata dönüştürüyoruz
                    formatted_date = parsed_date.strftime('%Y%m%d%H%M%S.%f')
                    return formatted_date
            except ValueError:
                return convertDate(date_str[:-1])
        """

        def convertDate(date_str):
            try:
                return date_str[:26]
                # Öncelikle tarih-zaman değerinin tipini kontrol ediyoruz
                if not isinstance(date_str, str):
                    raise ValueError(f"Geçersiz tarih-zaman formatı: {date_str}, tür: {type(date_str)}")

                print("datest türü:", type(date_str), "değer:", date_str)

                # Mikro saniye kısmını 6 haneye indiriyoruz
                if '.' in date_str:
                    main_part, microseconds = date_str.split('.')
                    microseconds = microseconds[:6]  # İlk 6 haneyi al
                    date_str = f"{main_part}.{microseconds}"

                # Tarihi belirli bir formata parse ediyoruz
                parsed_date = datetime.strptime(date_str, '%Y-%m-%d %H:%M:%S.%f')
                print("parsed date:", parsed_date)

                # Hedef formata dönüştürüyoruz
                formatted_date = parsed_date.strftime('%Y%m%d%H%M%S.%f')
                return formatted_date

            except ValueError as e:
                print(f"Tarih dönüşüm hatası: {e}")
                return None
        



        #@mem.cache
        def read_processed_orders_file(processed_orders_file):
            with open(processed_orders_file, 'rb') as handle:
                return pickle.load(handle)

        processed_orders_file = f'{self.processed_orders_folder_path}marketreplay_{self.symbol}_{self.date.date()}.pkl'
        print("PROCESS ORDERS FILE", processed_orders_file)
        if os.path.isfile(processed_orders_file):
            print(f'Processed file exists for {self.symbol} and {self.date.date()}: {processed_orders_file}')
            return read_processed_orders_file(processed_orders_file)
        else:
            print(f'Processed file does not exist for {self.symbol} and {self.date.date()}, processing...')
            print(self.orders_file_path)
            orders_df = pd.read_csv(self.orders_file_path)###35 yapcaz
            print(orders_df)
            print(orders_df.tail())
            print("COLUMNS::", orders_df.columns)
            #all_columns = orders_df.columns[0].split('|')
            #orders_df = orders_df[orders_df.columns[0]].str.split('|', 16, expand=True)
            #orders_df.columns = all_columns
            #print(all_columns)
            orders_df = orders_df[L3OrdersProcessor.COLUMNS]
            print("COLUMNS", orders_df.columns)

            orders_df['BUY_SELL_FLAG'] = orders_df['BUY_SELL_FLAG']#.astype(int).replace(L3OrdersProcessor.DIRECTION)
            orders_df['TIMESTAMP'] = orders_df['TIMESTAMP'].astype(str).apply(convertDate)
            print("WRITE THIS", orders_df['TIMESTAMP'])
            orders_df['SIZE'] = orders_df['SIZE'].astype(int)
            orders_df['PRICE'] = orders_df['PRICE'].astype(float) * 100
            orders_df['PRICE'] = orders_df['PRICE'].astype(int)
            print("CAUTION",  self.end_time,  "****", self.start_time)
            orders_df['TIMESTAMP'] = pd.to_datetime(orders_df['TIMESTAMP'])
            orders_df = orders_df.loc[(orders_df.TIMESTAMP >= self.start_time) & (orders_df.TIMESTAMP < self.end_time)]
            orders_df.set_index('TIMESTAMP', inplace=True)
            
            log_print(f"Number of Orders: {len(orders_df)}")
            orders_dict = {k: g.to_dict(orient='records') for k, g in orders_df.groupby(level=0)}
            
            with open(processed_orders_file, 'wb') as handle:
                pickle.dump(orders_dict, handle, protocol=pickle.HIGHEST_PROTOCOL)
                print(f'processed file created as {processed_orders_file}')
            return orders_dict
