# Cache observations

## Observed cache results

Four local runs on 9 December 2026 showed two new reports and two cache hits. Latency comes from LangSmith. Stored-run token and cost values come from LangSmith; hit values come from Bifrost:

| Question | Cache | Latency | Tokens shown | Cost shown |
| --- | --- | ---: | ---: | ---: |
| How do I install LangGraph? | Stored | 12.21 s | 5.576K | $0.0008829 |
| What is LangGraph used for? | Hit | 1.95 s | 6.878K | $0.0011 |
| What is LangGraph in simple terms? | Hit | 1.98 s | 4.225K | $0.0007 |
| What is LangGraph? | Stored | 14.16 s | 8.127K | $0.001219 |

The research runs averaged **13.19 seconds**. The hits averaged **1.97 seconds**. In this small sample, a hit took **11.22 seconds less**, an **85% reduction in elapsed time**. These runs do not establish a general performance rate.

The research runs showed **13.703K tokens** and **$0.0021019** combined. The cache hits showed **11.103K tokens** and **$0.0018** combined: 9,890 input tokens and 1,213 output tokens. The Decisions API used its free tier. The dashboards do not measure all provider charges, so this sample does not establish monetary savings.
