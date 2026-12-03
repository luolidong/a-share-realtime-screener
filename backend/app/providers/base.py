from abc import ABC, abstractmethod
import pandas as pd


class StockDataProvider(ABC):
    @abstractmethod
    def get_realtime_quotes(self) -> pd.DataFrame:
        raise NotImplementedError

    @abstractmethod
    def get_realtime_money_flow(self) -> pd.DataFrame:
        raise NotImplementedError

    def get_recent_money_flow(self, codes: list[str], days: int, threshold: float) -> pd.DataFrame:
        """Return one row per stock with latest and minimum daily amounts for the requested sessions."""
        raise NotImplementedError

    @abstractmethod
    def get_financial_growth(self) -> pd.DataFrame:
        raise NotImplementedError
