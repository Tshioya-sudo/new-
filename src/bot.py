"""
競輪予想LINE Bot - メインモジュール
朝の予想配信と夜の結果報告・反省会を制御
"""
import os
import sys
import logging
from datetime import datetime
from pathlib import Path

from linebot.v3 import WebhookHandler
from linebot.v3.messaging import (
    Configuration,
    ApiClient,
    MessagingApi,
    PushMessageRequest,
    TextMessage,
)

# ローカルモジュール
sys.path.insert(0, str(Path(__file__).parent))
from scraper import KeirinScraper, RaceInfo, create_demo_race_info
from ai_engine import TeppanNoMamoruEngine, PredictionResult, to_dict
from trader import BankrollManager, BetRecord

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)


class KeirinBot:
    """競輪予想LINE Bot"""
    
    def __init__(self, data_dir: str = "data"):
        """
        Args:
            data_dir: データディレクトリパス
        """
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        
        # LINE API設定
        self.line_channel_token = os.getenv("LINE_CHANNEL_ACCESS_TOKEN")
        self.line_user_id = os.getenv("LINE_USER_ID")
        
        # 各モジュール初期化
        self.scraper = KeirinScraper()
        self.trader = BankrollManager(str(self.data_dir / "data.json"))
        
        # AI Engine（環境変数がある場合のみ初期化）
        self.ai_engine = None
        if os.getenv("GEMINI_API_KEY"):
            try:
                self.ai_engine = TeppanNoMamoruEngine()
            except Exception as e:
                logger.warning(f"AI Engine initialization failed: {e}")
    
    def _send_line_message(self, message: str) -> bool:
        """
        LINEメッセージを送信
        
        Args:
            message: 送信するメッセージ
            
        Returns:
            bool: 送信成功したか
        """
        if not self.line_channel_token or not self.line_user_id:
            logger.warning("LINE credentials not configured. Printing to console instead.")
            print("\n" + "=" * 50)
            print("[LINE Message Preview]")
            print("=" * 50)
            print(message)
            print("=" * 50 + "\n")
            return False
        
        try:
            configuration = Configuration(access_token=self.line_channel_token)
            with ApiClient(configuration) as api_client:
                line_bot_api = MessagingApi(api_client)
                
                line_bot_api.push_message(
                    PushMessageRequest(
                        to=self.line_user_id,
                        messages=[TextMessage(text=message)]
                    )
                )
            
            logger.info("LINE message sent successfully")
            return True
            
        except Exception as e:
            logger.error(f"Failed to send LINE message: {e}")
            return False
    
    def _format_prediction_message(self, race: RaceInfo, 
                                   prediction: PredictionResult,
                                   bet_record: BetRecord) -> str:
        """予想メッセージをフォーマット"""
        
        decision_emoji = "🔥" if prediction.decision == "GO" else "⏸️"
        
        lines = [
            f"🚴 【鉄板の守 本日の予想】",
            f"",
            f"📍 {race.velodrome} {race.race_number}R",
            f"🏟️ {race.bank_type}バンク / {race.race_grade}",
            f"",
            f"{decision_emoji} 判定: {prediction.decision}",
            f"📊 自信度: {prediction.confidence_score:.0%}",
        ]
        
        if prediction.decision == "GO" and prediction.bet_recommendation:
            lines.extend([
                f"",
                f"🎯 買い目（{prediction.bet_recommendation.bet_type}）",
            ])
            for combo in prediction.bet_recommendation.combinations:
                lines.append(f"   {combo}")
            
            lines.extend([
                f"",
                f"💰 投資額: ¥{bet_record.bet_amount:,}",
            ])
        
        lines.extend([
            f"",
            f"📝 分析:",
            f"{prediction.reasoning}",
            f"",
            f"⚠️ リスク要因（{prediction.devils_proof.risk_probability:.0%}）",
        ])
        
        for scenario in prediction.devils_proof.scenarios[:2]:  # 2つまで表示
            lines.append(f"・{scenario}")
        
        lines.extend([
            f"",
            f"💬 {prediction.comment}",
        ])
        
        return "\n".join(lines)
    
    def _format_result_message(self, bet_record: BetRecord, 
                               actual_result: dict,
                               reflection: str) -> str:
        """結果報告メッセージをフォーマット"""
        
        result_emoji = "🎉" if bet_record.is_won else "😢"
        
        lines = [
            f"🌙 【本日の結果報告】",
            f"",
            f"📍 {bet_record.race_id}",
            f"",
            f"{result_emoji} 結果: {'的中！' if bet_record.is_won else '不的中...'}",
        ]
        
        if actual_result:
            finish_order = actual_result.get("finish_order", [])
            if finish_order:
                order_str = "-".join(map(str, finish_order[:3]))
                lines.append(f"🏁 着順: {order_str}")
            
            pattern = actual_result.get("winning_pattern", "")
            if pattern:
                lines.append(f"💨 決まり手: {pattern}")
        
        if bet_record.is_won:
            lines.extend([
                f"",
                f"💰 投資: ¥{bet_record.bet_amount:,}",
                f"💵 払戻: ¥{bet_record.actual_return:,}",
                f"📈 収支: +¥{bet_record.actual_return - bet_record.bet_amount:,}",
            ])
        else:
            lines.extend([
                f"",
                f"💸 損失: -¥{bet_record.bet_amount:,}",
            ])
        
        lines.extend([
            f"",
            f"📖 【反省会】",
            f"{reflection}",
        ])
        
        # 現在の収支サマリー
        report = self.trader.generate_report()
        summary_lines = [l for l in report.split("\n") if "現在の資金" in l or "損益" in l]
        if summary_lines:
            lines.extend([
                f"",
                f"📊 現在の状況",
            ])
            lines.extend(summary_lines)
        
        return "\n".join(lines)
    
    def run_morning_job(self, target_velodrome: str = None, demo_mode: bool = False):
        """
        朝のジョブ: データ取得・予想・投票予約
        
        Args:
            target_velodrome: 対象競輪場（指定なしの場合は全場）
            demo_mode: デモモード（スクレイピングなし）
        """
        logger.info("=" * 50)
        logger.info("Starting morning job")
        logger.info("=" * 50)
        
        today = datetime.now()
        
        # デモモードの場合はダミーデータを使用
        if demo_mode:
            logger.info("Running in demo mode")
            races = [create_demo_race_info()]
        else:
            # レース一覧取得
            schedule = self.scraper.get_race_schedule(today)
            
            if target_velodrome:
                schedule = [r for r in schedule if target_velodrome in r.get("velodrome", "")]
            
            if not schedule:
                logger.info("No races found for today")
                self._send_line_message("🚴 本日の対象レースはありません。")
                return
            
            # レース詳細取得
            races = []
            for race_info in schedule[:5]:  # 最大5レース
                detail = self.scraper.get_race_detail(race_info["url"])
                if detail:
                    races.append(detail)
        
        # 各レースの予想
        go_predictions = []
        
        for race in races:
            logger.info(f"Processing: {race.velodrome} {race.race_number}R")
            
            # AI予想（エンジンがない場合はスキップ）
            if self.ai_engine:
                prediction = self.ai_engine.predict(race)
            else:
                # デモ用のダミー予想
                from ai_engine import DevilsProof, BetRecommendation
                prediction = PredictionResult(
                    race_id=race.race_id,
                    reasoning="デモモード: AI Engineが設定されていません",
                    devils_proof=DevilsProof(["デモ用シナリオ"], 0.05),
                    decision="GO",
                    confidence_score=0.75,
                    bet_recommendation=BetRecommendation("3rentan", ["1-2-3"]),
                    comment="これはデモ予想です"
                )
            
            # ベット記録
            bet_record = self.trader.place_bet(
                race_id=race.race_id,
                decision=prediction.decision,
                confidence_score=prediction.confidence_score,
                bet_type=prediction.bet_recommendation.bet_type if prediction.bet_recommendation else "",
                combinations=prediction.bet_recommendation.combinations if prediction.bet_recommendation else []
            )
            
            if prediction.decision == "GO":
                go_predictions.append((race, prediction, bet_record))
        
        # GO判定が出たレースをLINE配信
        if go_predictions:
            for race, prediction, bet_record in go_predictions:
                message = self._format_prediction_message(race, prediction, bet_record)
                self._send_line_message(message)
        else:
            self._send_line_message(
                "🚴 【本日の予想】\n\n"
                "鉄板の守の判定: 本日は全レース見送り（KEN）です。\n"
                "リスクが高いと判断しました。明日に期待！"
            )
        
        logger.info(f"Morning job completed. GO predictions: {len(go_predictions)}")
    
    def run_night_job(self, demo_mode: bool = False):
        """
        夜のジョブ: 結果確認・収支集計・反省会
        
        Args:
            demo_mode: デモモード
        """
        logger.info("=" * 50)
        logger.info("Starting night job")
        logger.info("=" * 50)
        
        # 未精算のベットを取得
        unsettled_bets = self.trader.get_unsettled_bets()
        
        if not unsettled_bets:
            logger.info("No unsettled bets found")
            # 日次レポートのみ送信
            report = self.trader.generate_report()
            self._send_line_message(f"🌙 【本日の収支報告】\n\n{report}")
            return
        
        # 各ベットの結果を確認
        for bet in unsettled_bets:
            logger.info(f"Checking result for: {bet.race_id}")
            
            if demo_mode:
                # デモモード: ランダムな結果を生成
                import random
                is_won = random.random() > 0.6  # 40%の確率で的中
                payout = bet.bet_amount * random.randint(5, 20) if is_won else 0
                actual_result = {
                    "finish_order": [1, 2, 4],
                    "winning_pattern": "捲り",
                    "payouts": {"3連単": payout}
                }
            else:
                # 実際の結果を取得
                # Note: race_idからURLを復元する必要あり（実装時に調整）
                actual_result = None  # self.scraper.get_race_result(race_url)
                
                if not actual_result:
                    logger.warning(f"Could not get result for {bet.race_id}")
                    continue
                
                # 的中判定
                finish_order = actual_result.get("finish_order", [])[:3]
                is_won = False
                payout = 0
                
                if finish_order and bet.combinations:
                    result_combo = "-".join(map(str, finish_order))
                    if result_combo in bet.combinations:
                        is_won = True
                        payout = actual_result.get("payouts", {}).get("3連単", 0)
            
            # ベット精算
            settled_bet = self.trader.settle_bet(bet.bet_id, is_won, payout)
            
            # 反省コメント生成
            if self.ai_engine and not is_won:
                # AI反省会（実装時にrace_infoを渡す）
                reflection = "AI反省会機能は実装中です。"
            else:
                if is_won:
                    reflection = "的中おめでとう！予想通りの展開でした。"
                else:
                    reflection = "今回は残念でした。次回の糧にします。"
            
            # 学習ログ追加
            self.trader.add_learning_log(
                race_id=bet.race_id,
                prediction_summary=f"買い目: {bet.combinations}",
                result_summary=str(actual_result),
                reflection=reflection
            )
            
            # 結果メッセージ送信
            message = self._format_result_message(settled_bet, actual_result, reflection)
            self._send_line_message(message)
        
        # 最終的な日次レポート
        report = self.trader.generate_report()
        self._send_line_message(report)
        
        logger.info("Night job completed")
    
    def run_full_demo(self):
        """フルデモ実行（開発・テスト用）"""
        logger.info("Running full demo...")
        
        print("\n" + "=" * 60)
        print("🚴 競輪予想Bot - フルデモ実行")
        print("=" * 60)
        
        # 朝のジョブ
        print("\n📌 朝のジョブ（予想配信）を実行中...")
        self.run_morning_job(demo_mode=True)
        
        # 夜のジョブ
        print("\n📌 夜のジョブ（結果報告）を実行中...")
        self.run_night_job(demo_mode=True)
        
        print("\n" + "=" * 60)
        print("デモ完了！")
        print("=" * 60)


def main():
    """メインエントリーポイント"""
    import argparse
    
    parser = argparse.ArgumentParser(description="競輪予想LINE Bot")
    parser.add_argument(
        "job", 
        choices=["morning", "night", "demo", "report"],
        help="実行するジョブ"
    )
    parser.add_argument(
        "--velodrome",
        help="対象競輪場（省略時は全場）"
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="デモモード（スクレイピングなし）"
    )
    
    args = parser.parse_args()
    
    # データディレクトリはスクリプトの親ディレクトリ/data
    script_dir = Path(__file__).parent.parent
    data_dir = script_dir / "data"
    
    bot = KeirinBot(data_dir=str(data_dir))
    
    if args.job == "morning":
        bot.run_morning_job(target_velodrome=args.velodrome, demo_mode=args.demo)
    elif args.job == "night":
        bot.run_night_job(demo_mode=args.demo)
    elif args.job == "demo":
        bot.run_full_demo()
    elif args.job == "report":
        report = bot.trader.generate_report()
        print(report)


if __name__ == "__main__":
    main()
