# Sample Data & Verification Fixtures (`AI-037-PS-026`)

Program state runs deterministically in memory from explicit CSV and command-file inputs.

## Files Included

| File | Description |
| --- | --- |
| `members.csv` | 15 registered programme members (`MEM-1001` through `MEM-1015`) across `SILVER`, `GOLD`, and `PLATINUM` tiers. |
| `merchant_map.csv` | 16 merchants mapped across all 8 `MerchantCategory` buckets with `is_partner` flags. |
| `commands_40m.txt` | 471 deterministic operations over 40+ months (`2023-01` to `2026-05`): spends, refunds, redemptions, disputes, transfers, and monthly batch jobs. |
| `expected_statements_9_members.json` | Golden JSON statements for visible members `MEM-1001` to `MEM-1009` at `2026-05-01`. |
| `expected_statements_9_members.txt` | Human-readable formatted statement reports for `MEM-1001` to `MEM-1009`. |
| `demo_5min_commands.txt` | Self-contained 5-minute demo walkthrough covering the main loyalty lifecycle and two mandatory edge cases. |

## Running the 40-Month Batch Simulation

```powershell
python main.py --members data/members.csv --merchants data/merchant_map.csv --input data/commands_40m.txt --output result.txt
```

## Running the 5-Minute Demo Script

```powershell
python main.py --input data/demo_5min_commands.txt
```
