AGENT TRAINING CONTROL UI — ആദ്യ പതിപ്പ്

ഈ പാക്കേജിൽ Python standard library മാത്രം ഉപയോഗിക്കുന്ന Browser Dashboard ഉണ്ട്.
ഇപ്പോൾ ഇത് Start/Pause/Resume/Stop session state, status cards, agent connection status,
VS Code Terminal/ഫയൽ logs എന്നിവ കാണിക്കുന്നു. Research Lab adapter ഇപ്പോഴും ബന്ധിപ്പിച്ചിട്ടില്ല.
അതുകൊണ്ട് ഇത് യഥാർത്ഥ agent training നടത്തിയതായി അവകാശപ്പെടുന്നില്ല; MT5-ലേക്ക് order അയയ്ക്കുകയുമില്ല.

സ്ഥാപിക്കൽ:
1. നിങ്ങളുടെ യഥാർത്ഥ tradingbot ഫോൾഡറിന്റെ backup എടുക്കുക.
2. ZIP-ലുള്ള manager/agent_training_ui ഫോൾഡർ നിങ്ങളുടെ project-ിലെ manager ഫോൾഡറിലേക്ക് പകർത്തുക.
3. VS Code terminal-ൽ project root-ൽ നിൽക്കുക (manager ഫോൾഡറിന്റെ പുറത്തെ tradingbot root).
4. പ്രവർത്തിപ്പിക്കുക:
   python -m manager.agent_training_ui.server
5. Browser-ൽ തുറക്കുക:
   http://127.0.0.1:8765
6. Terminal നിർത്താൻ Ctrl+C അമർത്തുക.

പ്രധാനമായി:
- ഈ ഘട്ടത്തിൽ നിലവിലുള്ള 14 Research Lab ഫയലുകൾ മാറ്റുന്നില്ല.
- Dashboard controls യഥാർത്ഥ training അല്ല; integration പൂർത്തിയാക്കിയശേഷമേ real training ആരംഭിക്കൂ.
- MT5 orders ഈ UI ഒരിക്കലും അയയ്ക്കുന്നില്ല.
- ആദ്യം local/demo environment-ൽ മാത്രം പരിശോധിക്കുക.
