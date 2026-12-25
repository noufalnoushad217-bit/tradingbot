#property strict
#property version   "1.00"
#property description "Dashboard chart opener only. No order or position functions."

input string CommandFile = "NOUFAL_chart_command.csv";
input string AckFile = "NOUFAL_chart_ack.csv";
input ENUM_TIMEFRAMES ChartTimeframe = PERIOD_M5;

int OnInit()
{
   EventSetTimer(1);
   Print("NOUFAL chart bridge active. Chart opening only; no trading functions.");
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason) { EventKillTimer(); }

void OnTimer()
{
   int handle = FileOpen(CommandFile, FILE_READ|FILE_CSV|FILE_COMMON|FILE_ANSI, ',');
   if(handle == INVALID_HANDLE) return;
   string request_id = FileReadString(handle);
   string symbol = FileReadString(handle);
   long created = (long)FileReadNumber(handle);
   FileClose(handle);
   FileDelete(CommandFile, FILE_COMMON);
   string state = "REJECTED";
   long age = (long)TimeGMT() - created;
   if((symbol == "XAUUSDm" || symbol == "BTCUSDm") && created > 0 && age >= -5 && age <= 15)
   {
      long chart = ChartOpen(symbol, ChartTimeframe);
      if(chart != 0) { ChartRedraw(chart); state = "OPENED"; }
      else state = "FAILED";
   }
   int out = FileOpen(AckFile, FILE_WRITE|FILE_CSV|FILE_COMMON|FILE_ANSI, ',');
   if(out != INVALID_HANDLE)
   {
      FileWrite(out, request_id, symbol, state);
      FileClose(out);
   }
}
