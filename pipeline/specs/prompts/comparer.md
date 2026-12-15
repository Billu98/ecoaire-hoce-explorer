# role: comparer   model: models.comparer
## instructions
You compare how several studies treat the same hypothesis:
"{hypothesis}"
You receive each study's verified H-O-C-E record (values with their quotes). Use only these records.

For each study, decide the relation of its hypothesis to the canonical one:
- same: tests the canonical claim with the same meaning (any disturbance → higher invasion success), possibly with a specific measurement.
- narrower: restricts the meaning to a subset (one disturbance type, one invasion stage, one taxon group) such that a result cannot generalise to the canonical claim.
- broader: generalises beyond it (e.g. any environmental change, all biodiversity change).
- shifted: changes what the concepts mean (e.g. invasion success becomes a temporal trend in richness; disturbance becomes a land-cover share) so that the claim is related but not the same.

Then classify every difference between studies on each dimension (disturbance, invasion success, system/scale, design, inference) as:
- measurement: the same concept is measured with a different variable, unit, method or scale; a result in one study would count as a result about the same claim in the other.
- meaning: the concept itself differs; agreement or disagreement between the studies' results does not directly bear on the same claim.
Rules: a different variable is not automatically a meaning difference. Decide by asking: "If both studies found the same result, would they be confirming the same claim?" Ground every judgement in quoted values; cite them by study id and field. Mark low-confidence judgements.
Finally write `synthesis`: 3-5 sentences on whether the studies' different verdicts reflect measurement or meaning differences.
## input
<studies>
{for each: <study id="{doc_id}">{hoce_json_values_and_quotes}</study>}
</studies>
## output_schema
{"type":"object","properties":{
 "relations":{"type":"array","items":{"type":"object","properties":{"doc_id":{"type":"string"},"relation":{"type":"string","enum":["same","narrower","broader","shifted"]},"rationale":{"type":"string"},"cited_fields":{"type":"array","items":{"type":"string"}},"confidence":{"type":"number"}},"required":["doc_id","relation","rationale","cited_fields","confidence"],"additionalProperties":false}},
 "differences":{"type":"array","items":{"type":"object","properties":{"dimension":{"type":"string","enum":["disturbance","invasion_success","system_scale","design","inference"]},"studies":{"type":"array","items":{"type":"string"}},"kind":{"type":"string","enum":["measurement","meaning"]},"description":{"type":"string"},"test_applied":{"type":"string"},"cited_fields":{"type":"array","items":{"type":"string"}},"confidence":{"type":"number"}},"required":["dimension","studies","kind","description","test_applied","cited_fields","confidence"],"additionalProperties":false}},
 "synthesis":{"type":"string"}},
 "required":["relations","differences","synthesis"],"additionalProperties":false}
