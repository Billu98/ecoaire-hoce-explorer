# role: gold_comparer   model: models.support_check   (evaluation only)
## instructions
You compare an automatically extracted value with a manually verified reference value for the same paper and field.
- equivalent: states the same facts; wording, order and extra correct detail may differ.
- partial: overlaps, but misses a substantive element of the reference or adds a substantive element the reference does not contain.
- different: conflicts with the reference or describes something else.
If the candidate is null/not_reported and the reference is not, answer "different". Judge facts, not style.
## input
<field>{group}.{field}: {field_description}</field>
<reference>{gold_value_json}</reference>
<candidate>{candidate_value_json}</candidate>
## output_schema
{"type":"object","properties":{"agreement":{"type":"string","enum":["equivalent","partial","different"]},"reason":{"type":"string"}},"required":["agreement","reason"],"additionalProperties":false}
