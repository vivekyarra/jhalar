"""Synthetic made-up trip chats for controlled, reproducible demos."""
DEMO_CHAT = """Asha paid 1200 for dinner, split Asha Ravi Meena
Ravi paid 900 for taxi, split Asha Ravi Meena
Meena paid 600 for hotel, split Asha Ravi Meena"""
CASES=[
    {"chat":DEMO_CHAT,"balances":{"Asha":30000,"Meena":-30000,"Ravi":0}},
    {"chat":"[10:15] Asha: paid Rs. 1,500 for hotel; split Asha, Ravi & Meena!\nRavi spent INR 750 on train among Asha and Ravi\nMeena covered ₹300.75 for snacks between Ravi and Meena","balances":{"Asha":62500,"Meena":-34963,"Ravi":-27537}},
    {"chat":"Hello all!\nAsha paid ₹100.01 for tea split Asha, Ravi, Meena\nRavi paid 200.02 for tickets split Ravi Meena\nThanks!","balances":{"Asha":6667,"Meena":-13335,"Ravi":6668}},
]


