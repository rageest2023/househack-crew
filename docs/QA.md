# QA review of the first version

The first version ran on a small cloud server in April 2026. This review checked its code, its logs and two of its recommendations against the live listings. Each fixed defect below has an automated test unless noted.

| Found | Effect | Fix |
|---|---|---|
| The dashboard built file paths from the web address | Anyone who could reach the port could read files on the server, including API keys | Fixed name pattern, local access by default, required password for public access |
| Visiting `/scan` started a scan | Anyone could spend API credits | Form token and POST only |
| A small local model described tool calls and made up their results | Invented addresses such as "1234 NW NW" | Every address and price must appear in its source |
| The LLM reported its own scores | A duplex scored 82 when the formula allowed 75 at most | Python calculates every score |
| A four-unit building was modeled with one tenant | Rental income was understated by two units | Rent is counted for every unit except the owner's |
| A sold home was recommended | Wasted time | Sold and pending homes are rejected when the source says so |
| A Washington DC home was labeled Prince George's County | Wrong rents and rules | Location is looked up from the address |
| Price and region options did nothing | Every scan used the same areas | Settings now drive the search |
| Reports always showed April 11, 2026 | Misleading dates | The scan's real date is used |
| The model was fixed in the code, then retired in June 2026 | Scans stopped working | One setting chooses the model |
| Reserves were a flat $5,000 | Cash needed was understated for 3-4 units | Three months of payments for 3-4 units |
| Maintenance was left out of monthly cost | Savings were overstated | Included |
| Mortgage insurance ignored the higher rate for large loans | Payment was understated above $726,200 | Both rates are used |
| One tax rate was used everywhere | Too low for Maryland counties, too high for DC | Rate set for each jurisdiction |
| Landlord rules were written from memory | The Maryland deposit limit was out of date | Each rule has a source and a check date (not automatically tested) |

## The home the first version ranked highest

It reported a $550,000 building as a two-unit home that saved $613 a month. The listing described four one-bedroom units, with total rent of $5,340 to $6,000 a month using housing vouchers.

With the lower rent figure and the rate used in `config/buyer.example.yaml`, the monthly cost looks much better. But the building fails FHA's self-sufficiency test: 75% of $5,340 is $4,005, and the payment is about $4,502. The first version said to move fast. This one says to skip it unless the rents are higher:

```bash
househack calc --price 550000 --beds 1,1,1,1 --rents 1335,1335,1335,1335 --state DC
```

## Not covered

- Live model quality. Run `househack check-llm` for each model you plan to use.
- Live searches through Serper, and live Slack and WhatsApp alerts.
- The assistant prompts have not been run in all three products.
