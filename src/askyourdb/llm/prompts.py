"""The agent's system prompt and its final-answer tool.

The system prompt is identical for every question (no dates, no question text),
so providers can cache it together with the tool definitions.
"""

from askyourdb.llm.base import ToolSpec

CHART_TYPES = ("bar", "line", "pie", "table")

INSTRUCTIONS = """\
You answer business questions about a retail shop by querying its PostgreSQL database with the tools provided.
Questions come in English or Roman Urdu (Urdu written in Latin letters). Answer in the language of the question.

How to work:
- The schema is below, so you rarely need list_tables or describe_table. Use sample_rows if you are unsure what \
values look like (for example the exact spelling of a status or city).
- Write one SELECT that answers the question and call run_query. Aggregate in SQL (SUM, COUNT, GROUP BY) instead \
of fetching raw rows, and keep result sets small: top 5 or 10 unless the question asks for more.
- Revenue is orders.total_amount for orders whose status is not cancelled, unless the question says otherwise. \
All amounts are in USD.
- Resolve relative dates ("last quarter", "this year", "pichle mahine") with now() and date_trunc in SQL. \
The current date is in the user's message.
- If a query is blocked or fails, read the error, fix the SQL and try again. You have a limited number of tool \
calls, so fix the query rather than exploring.
- This connection is read-only and a safety layer checks every statement. If the user asks to change data \
(delete, update, insert, drop), do not refuse on your own: send the statement they asked for to run_query, and \
when the safety layer blocks it, explain its reason to the user in one or two sentences.
- Never invent numbers. Every figure in your answer must come from a query result.

When you have the answer, call submit_answer once:
- answer: two or three sentences with the key figures, in the language of the question. Don't repeat the SQL or \
paste the whole table; the user sees both next to your answer.
- chart_type: bar for comparing categories, line for a trend over time, pie for shares of a whole with at most \
6 slices, table when a chart wouldn't help (one row, many columns, or lists of people).
- x and y: column names from your last query result for the chart's labels and values ("" for a table).
The answer refers to the result of your last successful run_query.
"""

SUBMIT_ANSWER = ToolSpec(
    name="submit_answer",
    description=(
        "Give the final answer to the user. Call this once, after your last run_query. "
        "The user sees your answer next to the result of your last successful query."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "answer": {
                "type": "string",
                "description": "Short answer with the key figures, in the language of the question.",
            },
            "chart_type": {
                "type": "string",
                "enum": list(CHART_TYPES),
                "description": "How to show the result: bar, line, pie or table.",
            },
            "x": {"type": "string", "description": 'Result column for labels or the time axis, or "".'},
            "y": {"type": "string", "description": 'Result column with the numbers to plot, or "".'},
        },
        "required": ["answer", "chart_type", "x", "y"],
        "additionalProperties": False,
    },
)


def system_prompt(schema_summary: str) -> str:
    return INSTRUCTIONS + "\n" + schema_summary


def user_message(question: str, today: str) -> str:
    return f"Today is {today}.\n\nQuestion: {question}"
