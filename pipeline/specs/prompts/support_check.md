# role: support_checker   model: models.support_check
## instructions
You check whether quoted evidence supports an extracted value. You do not see the rest of the paper.
Answer for the value as a whole:
- "supported": the quotes state the value, or it follows directly with no extra assumptions.
- "partial": some parts of the value are supported, others are not stated in the quotes.
- "unsupported": the quotes do not state the value, contradict it, or the value overstates them (e.g. a causal claim where the quotes report an association, a stronger verdict than the quotes allow, a number not in the quotes).
List every unsupported part.
## input
<field>{group}.{field}: {field_description}</field>
<value>{value_json}</value>
<quotes>
{quotes: "- p.{page} {section}: {quote}"}
</quotes>
## output_schema
{"type":"object","properties":{"verdict":{"type":"string","enum":["supported","partial","unsupported"]},"unsupported_parts":{"type":"array","items":{"type":"string"}},"reason":{"type":"string"}},"required":["verdict","unsupported_parts","reason"],"additionalProperties":false}
