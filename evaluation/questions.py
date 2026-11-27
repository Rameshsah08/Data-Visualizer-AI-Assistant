"""The 20 business questions used to test the assistant, with the correct answers computed by pandas.

Each entry: (question, kind, function(df) -> list of numbers that a correct answer must contain).
`kind` says whether a chart is requested ('chart') or not ('number').
"""


def _g(df, by, col, how):
    return getattr(df.groupby(by)[col], how)()


QUESTIONS = [
    ("What is the total sales?", "number", lambda d: [d["sales"].sum()]),
    ("What is the average profit?", "number", lambda d: [d["profit"].mean()]),
    ("What is the median quantity per order?", "number", lambda d: [d["quantity"].median()]),
    ("How many rows are in the data?", "number", lambda d: [len(d)]),
    ("How many sales values are missing?", "number", lambda d: [int(d["sales"].isna().sum())]),
    ("Which region has the highest total sales and what is it?", "number", lambda d: [_g(d, "region", "sales", "sum").max()]),
    ("Which region has the lowest total sales and what is it?", "number", lambda d: [_g(d, "region", "sales", "sum").min()]),
    ("Which category has the lowest total profit and what is it?", "number", lambda d: [_g(d, "category", "profit", "sum").min()]),
    ("Which category has the highest average profit and what is it?", "number", lambda d: [_g(d, "category", "profit", "mean").max()]),
    ("What is the maximum single sales value?", "number", lambda d: [d["sales"].max()]),
    ("What is the correlation between sales and profit?", "number", lambda d: [d["sales"].corr(d["profit"])]),
    ("What share of total sales comes from the biggest region, in percent?", "number",
     lambda d: [_g(d, "region", "sales", "sum").max() / d["sales"].sum() * 100]),
    ("Calculate total sales by region and draw a bar chart", "chart", lambda d: list(_g(d, "region", "sales", "sum"))),
    ("Show the average profit by category as a bar chart", "chart", lambda d: list(_g(d, "category", "profit", "mean"))),
    ("Show total sales by category as a pie chart", "chart", lambda d: list(_g(d, "category", "sales", "sum"))),
    ("Draw a line chart of total sales per month and tell me the best month's total", "chart",
     lambda d: [d.groupby(d["order_date"].dt.to_period("M"))["sales"].sum().max()]),
    ("What are the top 3 regions by total sales? Give their totals.", "number",
     lambda d: list(_g(d, "region", "sales", "sum").nlargest(3))),
    ("What is the average quantity in the East region?", "number", lambda d: [d[d["region"] == "East"]["quantity"].mean()]),
    ("What is the total profit in the West region?", "number", lambda d: [d[d["region"] == "West"]["profit"].sum()]),
    ("What is the 90th percentile of sales?", "number", lambda d: [d["sales"].quantile(0.9)]),
]
