"""
資金管理モジュール - 簡易ケリー基準によるバンクロール管理
"""
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional
from dataclasses import dataclass, asdict

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@dataclass
class BetRecord:
    """ベット記録"""
    bet_id: str
    race_id: str
    timestamp: str
    decision: str  # "GO" or "KEN"
    confidence_score: float
    bet_amount: int
    bet_type: str
    combinations: list
    expected_return: float
    actual_return: Optional[int] = None
    is_won: Optional[bool] = None
    result_checked: bool = False


@dataclass
class BankrollState:
    """バンクロール状態"""
    initial_amount: int
    current_amount: int
    last_updated: str


@dataclass
class Statistics:
    """統計情報"""
    total_bets: int
    wins: int
    losses: int
    ken_count: int  # 見送り回数
    total_wagered: int
    total_returned: int
    roi_percentage: float


class BankrollManager:
    """バンクロール管理クラス"""
    
    # 設定値
    INITIAL_BANKROLL = 10000  # 初期資金
    KELLY_MULTIPLIER = 0.1   # ケリー係数（リスク軽減のため10%）
    MAX_BET_RATIO = 0.1      # 最大ベット比率（資金の10%まで）
    MIN_BET_AMOUNT = 100     # 最小ベット額
    
    def __init__(self, data_path: str = "data/data.json"):
        """
        Args:
            data_path: データファイルパス
        """
        self.data_path = Path(data_path)
        self.data = self._load_data()
    
    def _load_data(self) -> dict:
        """データファイルを読み込み"""
        if self.data_path.exists():
            try:
                with open(self.data_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"Failed to load data: {e}")
        
        # 初期データ
        return {
            "bankroll": {
                "initial_amount": self.INITIAL_BANKROLL,
                "current_amount": self.INITIAL_BANKROLL,
                "last_updated": None
            },
            "statistics": {
                "total_bets": 0,
                "wins": 0,
                "losses": 0,
                "ken_count": 0,
                "total_wagered": 0,
                "total_returned": 0,
                "roi_percentage": 0.0
            },
            "bet_history": [],
            "learning_logs": []
        }
    
    def _save_data(self):
        """データファイルを保存"""
        self.data_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.data_path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        logger.info(f"Data saved to {self.data_path}")
    
    @property
    def current_bankroll(self) -> int:
        """現在の資金"""
        return self.data["bankroll"]["current_amount"]
    
    @property
    def statistics(self) -> Statistics:
        """統計情報を取得"""
        stats = self.data["statistics"]
        return Statistics(**stats)
    
    def calculate_bet_amount(self, confidence_score: float) -> int:
        """
        簡易ケリー基準でベット額を計算
        
        Formula: Bet = Bankroll * (confidence_score * KELLY_MULTIPLIER)
        
        Args:
            confidence_score: AI予想の自信度（0.0〜1.0）
            
        Returns:
            int: ベット額（100円単位に丸め）
        """
        bankroll = self.current_bankroll
        
        # ケリー基準に基づく計算
        raw_bet = bankroll * (confidence_score * self.KELLY_MULTIPLIER)
        
        # 最大ベット額のキャップ
        max_bet = bankroll * self.MAX_BET_RATIO
        capped_bet = min(raw_bet, max_bet)
        
        # 100円単位に切り捨て
        rounded_bet = int(capped_bet / 100) * 100
        
        # 最小ベット額の確認
        final_bet = max(rounded_bet, self.MIN_BET_AMOUNT)
        
        # 資金不足チェック
        if final_bet > bankroll:
            final_bet = int(bankroll / 100) * 100
        
        logger.info(
            f"Bet calculation: confidence={confidence_score:.2f}, "
            f"bankroll={bankroll}, bet={final_bet}"
        )
        
        return final_bet
    
    def place_bet(self, race_id: str, decision: str, confidence_score: float,
                  bet_type: str, combinations: list) -> BetRecord:
        """
        ベットを記録（仮想ベット）
        
        Args:
            race_id: レースID
            decision: 判定（"GO" or "KEN"）
            confidence_score: 自信度
            bet_type: 賭け式（"3rentan", "3renfuku"など）
            combinations: 買い目リスト
            
        Returns:
            BetRecord: ベット記録
        """
        timestamp = datetime.now().isoformat()
        bet_id = f"bet_{race_id}_{timestamp[:10]}"
        
        if decision == "KEN":
            # 見送りの場合
            bet_amount = 0
            self.data["statistics"]["ken_count"] += 1
        else:
            # GOの場合
            bet_amount = self.calculate_bet_amount(confidence_score)
            bet_amount_per_combo = bet_amount // len(combinations) if combinations else bet_amount
            bet_amount = bet_amount_per_combo * len(combinations)  # 端数調整
            
            # 資金から差し引き
            self.data["bankroll"]["current_amount"] -= bet_amount
            self.data["statistics"]["total_bets"] += 1
            self.data["statistics"]["total_wagered"] += bet_amount
        
        # 期待リターン（オッズを仮に10倍と仮定）
        expected_return = bet_amount * 10 * confidence_score if decision == "GO" else 0
        
        record = BetRecord(
            bet_id=bet_id,
            race_id=race_id,
            timestamp=timestamp,
            decision=decision,
            confidence_score=confidence_score,
            bet_amount=bet_amount,
            bet_type=bet_type,
            combinations=combinations,
            expected_return=expected_return
        )
        
        # 履歴に追加
        self.data["bet_history"].append(asdict(record))
        self.data["bankroll"]["last_updated"] = timestamp
        
        self._save_data()
        
        logger.info(
            f"Bet placed: {bet_id}, decision={decision}, "
            f"amount={bet_amount}, combinations={combinations}"
        )
        
        return record
    
    def settle_bet(self, bet_id: str, is_won: bool, payout: int = 0) -> Optional[BetRecord]:
        """
        ベット結果を精算
        
        Args:
            bet_id: ベットID
            is_won: 的中したか
            payout: 払戻金額
            
        Returns:
            BetRecord: 更新されたベット記録
        """
        # 該当するベット記録を探す
        for i, bet in enumerate(self.data["bet_history"]):
            if bet["bet_id"] == bet_id:
                # 結果を更新
                bet["is_won"] = is_won
                bet["actual_return"] = payout
                bet["result_checked"] = True
                
                if is_won:
                    # 的中時: 払戻金を加算
                    self.data["bankroll"]["current_amount"] += payout
                    self.data["statistics"]["wins"] += 1
                    self.data["statistics"]["total_returned"] += payout
                else:
                    # 不的中
                    self.data["statistics"]["losses"] += 1
                
                # ROI更新
                wagered = self.data["statistics"]["total_wagered"]
                returned = self.data["statistics"]["total_returned"]
                if wagered > 0:
                    self.data["statistics"]["roi_percentage"] = \
                        round((returned - wagered) / wagered * 100, 2)
                
                self.data["bankroll"]["last_updated"] = datetime.now().isoformat()
                self.data["bet_history"][i] = bet
                
                self._save_data()
                
                logger.info(
                    f"Bet settled: {bet_id}, won={is_won}, payout={payout}, "
                    f"new_bankroll={self.current_bankroll}"
                )
                
                return BetRecord(**bet)
        
        logger.warning(f"Bet not found: {bet_id}")
        return None
    
    def add_learning_log(self, race_id: str, prediction_summary: str, 
                        result_summary: str, reflection: str):
        """
        学習ログを追加（反省会用）
        
        Args:
            race_id: レースID
            prediction_summary: 予想の要約
            result_summary: 結果の要約
            reflection: 反省コメント
        """
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "race_id": race_id,
            "prediction_summary": prediction_summary,
            "result_summary": result_summary,
            "reflection": reflection
        }
        
        self.data["learning_logs"].append(log_entry)
        
        # 学習ログは最新100件まで保持
        if len(self.data["learning_logs"]) > 100:
            self.data["learning_logs"] = self.data["learning_logs"][-100:]
        
        self._save_data()
        logger.info(f"Learning log added for {race_id}")
    
    def get_unsettled_bets(self) -> list:
        """未精算のベット一覧を取得"""
        return [
            BetRecord(**bet) for bet in self.data["bet_history"]
            if not bet.get("result_checked", False) and bet["decision"] == "GO"
        ]
    
    def get_today_bets(self) -> list:
        """今日のベット一覧を取得"""
        today = datetime.now().strftime("%Y-%m-%d")
        return [
            BetRecord(**bet) for bet in self.data["bet_history"]
            if bet["timestamp"].startswith(today)
        ]
    
    def generate_report(self) -> str:
        """収支レポートを生成"""
        stats = self.statistics
        bankroll = self.current_bankroll
        initial = self.data["bankroll"]["initial_amount"]
        
        profit = bankroll - initial
        profit_sign = "+" if profit >= 0 else ""
        
        win_rate = (stats.wins / stats.total_bets * 100) if stats.total_bets > 0 else 0
        
        report = f"""
📊 【競輪Bot 収支レポート】

💰 現在の資金: ¥{bankroll:,}
   初期資金:   ¥{initial:,}
   損益:       {profit_sign}¥{profit:,}

📈 統計情報:
   総ベット数: {stats.total_bets}回
   的中:       {stats.wins}回
   不的中:     {stats.losses}回
   見送り:     {stats.ken_count}回
   勝率:       {win_rate:.1f}%

💵 投資効率:
   総投資額:   ¥{stats.total_wagered:,}
   総払戻額:   ¥{stats.total_returned:,}
   回収率:     {stats.roi_percentage:.1f}%
"""
        return report.strip()
    
    def reset_bankroll(self):
        """バンクロールをリセット（デバッグ用）"""
        self.data = {
            "bankroll": {
                "initial_amount": self.INITIAL_BANKROLL,
                "current_amount": self.INITIAL_BANKROLL,
                "last_updated": datetime.now().isoformat()
            },
            "statistics": {
                "total_bets": 0,
                "wins": 0,
                "losses": 0,
                "ken_count": 0,
                "total_wagered": 0,
                "total_returned": 0,
                "roi_percentage": 0.0
            },
            "bet_history": [],
            "learning_logs": []
        }
        self._save_data()
        logger.info("Bankroll reset to initial state")


if __name__ == "__main__":
    # テスト実行
    import tempfile
    import os
    
    # 一時ファイルでテスト
    with tempfile.TemporaryDirectory() as tmpdir:
        data_path = os.path.join(tmpdir, "data.json")
        manager = BankrollManager(data_path)
        
        print("=" * 50)
        print("バンクロール管理 - テスト実行")
        print("=" * 50)
        
        # 初期状態
        print(f"\n初期資金: ¥{manager.current_bankroll:,}")
        
        # ベット額計算テスト
        test_cases = [0.5, 0.7, 0.85, 0.95]
        print("\n【ベット額計算テスト】")
        for conf in test_cases:
            bet = manager.calculate_bet_amount(conf)
            print(f"  自信度 {conf:.0%} → ベット額: ¥{bet:,}")
        
        # ベット実行テスト
        print("\n【ベット実行テスト】")
        
        # GO判定のベット
        record1 = manager.place_bet(
            race_id="maebashi_11",
            decision="GO",
            confidence_score=0.82,
            bet_type="3rentan",
            combinations=["1-2-4", "1-2-7"]
        )
        print(f"  ベット1: {record1.bet_id}, 金額=¥{record1.bet_amount:,}")
        print(f"  残高: ¥{manager.current_bankroll:,}")
        
        # KEN判定のベット
        record2 = manager.place_bet(
            race_id="kawasaki_9",
            decision="KEN",
            confidence_score=0.45,
            bet_type="3rentan",
            combinations=[]
        )
        print(f"  ベット2: {record2.bet_id} (見送り)")
        
        # 結果精算テスト
        print("\n【結果精算テスト】")
        
        # 的中シナリオ
        settled = manager.settle_bet(record1.bet_id, is_won=True, payout=4800)
        print(f"  ベット1 的中! 払戻: ¥4,800")
        print(f"  残高: ¥{manager.current_bankroll:,}")
        
        # レポート出力
        print("\n" + "=" * 50)
        print(manager.generate_report())
