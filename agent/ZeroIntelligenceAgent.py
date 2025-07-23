from agent.TradingAgent import TradingAgent
from util.util import log_print

from math import sqrt
import numpy as np
import pandas as pd


class ZeroIntelligenceAgent(TradingAgent):

    def __init__(self, id, name, type, symbol='IBM', starting_cash=100000, sigma_n=1000,
                 r_bar=100000, kappa=0.05, sigma_s=100000, q_max=10,
                 sigma_pv=5000000, R_min=0, R_max=250, eta=1.0,
                 lambda_a=0.005, log_orders=False, random_state=None,
                 min_size=100, max_size=1000):

        # Base class init.
        super().__init__(id, name, type, starting_cash=starting_cash, log_orders=log_orders, random_state=random_state)

        # Store important parameters particular to the ZI agent.
        self.symbol = symbol
        self.sigma_n = sigma_n
        self.r_bar = r_bar
        self.kappa = kappa
        self.sigma_s = sigma_s
        self.q_max = q_max
        self.sigma_pv = sigma_pv
        self.R_min = R_min
        self.R_max = R_max
        self.eta = eta
        self.lambda_a = lambda_a
        self.min_size = min_size
        self.max_size = max_size 

        self.trading = False
        self.state = 'AWAITING_WAKEUP'
        self.r_t = r_bar
        self.sigma_t = 0
        self.prev_wake_time = None

        self.theta = [int(x) for x in sorted(
            np.round(self.random_state.normal(loc=0, scale=sqrt(sigma_pv), size=(q_max * 2)+10)).tolist(),
            reverse=True)]

    def kernelStarting(self, startTime):
        super().kernelStarting(startTime)
        self.oracle = self.kernel.oracle

    def kernelStopping(self):
        super().kernelStopping()
        H = int(round(self.getHoldings(self.symbol), -2) / 100)
        
        if self.symbol != 'ETF':
            rT = self.oracle.observePrice(self.symbol, self.currentTime, sigma_n=0, random_state=self.random_state)
        else:
            portfolio_rT, rT = self.oracle.observePortfolioPrice(self.symbol, self.portfolio, self.currentTime,
                                                                 sigma_n=0, random_state=self.random_state)
        if H > 0:
            surplus = sum([self.theta[x + self.q_max - 1] for x in range(1, H + 1)])
        elif H < 0:
            surplus = -sum([self.theta[x + self.q_max - 1] for x in range(H + 1, 1)])
        else:
            surplus = 0
            
        surplus += rT * H
        surplus += self.holdings['CASH'] - self.starting_cash
        self.logEvent('FINAL_VALUATION', surplus, True)

    def wakeup(self, currentTime):
        super().wakeup(currentTime)
        self.state = 'INACTIVE'

        if not self.mkt_open or not self.mkt_close:
            return
        else:
            if not self.trading:
                self.trading = True
                log_print("{} is ready to start trading now.", self.name)

        if self.mkt_closed and (self.symbol in self.daily_close_price):
            return

        delta_time = self.random_state.exponential(scale=1.0 / self.lambda_a)
        self.setWakeup(currentTime + pd.Timedelta('{}ns'.format(int(round(delta_time)))))

        if self.mkt_closed and (not self.symbol in self.daily_close_price):
            self.getCurrentSpread(self.symbol)
            self.state = 'AWAITING_SPREAD'
            return

        self.cancelOrders()

        if type(self) == ZeroIntelligenceAgent:
            self.getCurrentSpread(self.symbol)
            self.state = 'AWAITING_SPREAD'
        else:
            self.state = 'ACTIVE'

    def updateEstimates(self):
        obs_t = self.oracle.observePrice(self.symbol, self.currentTime, sigma_n=self.sigma_n,
                                         random_state=self.random_state)
        q = int(self.getHoldings(self.symbol) / 100)

        if q >= self.q_max: buy = False
        elif q <= -self.q_max: buy = True
        else: buy = bool(self.random_state.randint(0, 2))

        if self.prev_wake_time is None: self.prev_wake_time = self.mkt_open
        delta = (self.currentTime - self.prev_wake_time) / np.timedelta64(1, 'ns')
        
        r_tprime = (1 - (1 - self.kappa) ** delta) * self.r_bar + ((1 - self.kappa) ** delta) * self.r_t
        sigma_tprime = ((1 - self.kappa) ** (2 * delta)) * self.sigma_t + \
                       ((1 - (1 - self.kappa) ** (2 * delta)) / (1 - (1 - self.kappa) ** 2)) * self.sigma_s

        self.r_t = (self.sigma_n / (self.sigma_n + sigma_tprime)) * r_tprime + \
                   (sigma_tprime / (self.sigma_n + sigma_tprime)) * obs_t
        self.sigma_t = (self.sigma_n * self.sigma_t) / (self.sigma_n + self.sigma_t)

        delta = max(0, (self.mkt_close - self.currentTime) / np.timedelta64(1, 'ns'))
        r_T = (1 - (1 - self.kappa) ** delta) * self.r_bar + ((1 - self.kappa) ** delta) * self.r_t
        r_T = int(round(r_T))

        self.prev_wake_time = self.currentTime
        q += (self.q_max - 1)
        theta = self.theta[q + 1 if buy else q]
        v = r_T + theta
        return v, buy

    def placeOrder(self):
        v, buy = self.updateEstimates()
        R = self.random_state.randint(self.R_min, self.R_max + 1)
        p = v - R if buy else v + R

        bid, bid_vol, ask, ask_vol = self.getKnownBidAsk(self.symbol)
        if buy and ask_vol > 0 and v - ask >= (self.eta * R):
            p = ask
        elif (not buy) and bid_vol > 0 and bid - v >= (self.eta * R):
            p = bid

        # The error was here: changed self.random to self.random_state
        size = self.random_state.randint(self.min_size, self.max_size + 1)
        self.placeLimitOrder(self.symbol, size, buy, p)

    def receiveMessage(self, currentTime, msg):
        super().receiveMessage(currentTime, msg)
        if self.state == 'AWAITING_SPREAD' and msg.body['msg'] == 'QUERY_SPREAD':
            if self.mkt_closed: return
            self.placeOrder()
            self.state = 'AWAITING_WAKEUP'

    def cancelOrders(self):
        if not self.orders: return
        for id, order in self.orders.items():
            self.cancelOrder(order)

    def getWakeFrequency(self):
        return pd.Timedelta(self.random_state.randint(low=0, high=100), unit='ns')