from typing import Literal, get_args

TransactionTypeName = Literal[
    "income",
    "expense",
    "investment",
    "investment_return",
    "loan_taken",
    "loan_repaid",
    "loan_given",
    "loan_collected",
]
TRANSACTION_TYPES = get_args(TransactionTypeName)
CASH_IN_TYPES = ("income", "investment_return", "loan_taken", "loan_collected")
CASH_OUT_TYPES = ("expense", "investment", "loan_repaid", "loan_given")

TYPE_ALIASES = {
    "income": "income",
    "credit": "income",
    "credited": "income",
    "expense": "expense",
    "debit": "expense",
    "investment": "investment",
    "invested": "investment",
    "investment_return": "investment_return",
    "loan_taken": "loan_taken",
    "loan_repaid": "loan_repaid",
    "emi": "loan_repaid",
    "loan_given": "loan_given",
    "loan_collected": "loan_collected",
}
