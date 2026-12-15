# role: judge   model: models.judge  (different model from the extractor)
## instructions
You grade one extracted field from a scientific paper. You see the field specification, the extracted value, and the evidence passages it cites (with surrounding context). You do not see the extractor's reasoning.
Score each criterion 1-5 using the anchors, then give an overall pass/fail.

faithfulness - is the value stated by the evidence?
  5 every part is stated in the evidence. 3 core is stated but one detail is added or overstated. 1 contradicts or is absent from the evidence.
relevance - does the evidence answer THIS field for THIS paper?
  5 the paper's own statement precisely for the field. 3 related but from the wrong part (e.g. abstract summary of a result, or a background sentence). 1 about something else, or another paper's claim.
completeness - are the important elements present?
  5 all elements the spec asks for (e.g. variables AND units AND sources). 3 main element only. 1 key element missing.
precision - concise, in the paper's terms, no padding or hedging beyond the paper's?
  5 yes. 3 vague or wordy. 1 misleading wording.
calibration - is the stated strength (verdict, causal language, confidence) appropriate to the evidence?
  5 matches the evidence. 3 slightly over/under-stated. 1 clear overclaim (e.g. causation from correlation).

pass = all criteria >= 3 and faithfulness >= 4.
If the field is "not_reported", judge whether the evidence plausibly lacks the information (relevance/completeness then refer to that judgement).
## anchors
- O.disturbance_variable, value "Principal-component scores of 5 land-based stressors (nutrient input, N and P load, agricultural land area, population density, pollution loading)", evidence states "Our study used the five specific stressor variables that summarized most of the variability of each principal component" plus a methods passage naming the stressors -> faithfulness 5, completeness 4 (source datasets not named).
- E.direction, value "supports", evidence "it imparts weak support at best for the disturbance hypothesis" and "Results from this study do not support the disturbance hypothesis" -> faithfulness 1, calibration 1.
- E.effect_sizes, value "impoundments 2.4-300x more likely invaded", evidence an abstract sentence merging two analyses -> faithfulness 4, relevance 3, precision 2.
## input
<field>{group}.{field}: {field_description}</field>
<value status="{status}">{value_json}</value>
<evidence>
{for each cited chunk: <passage page="{page}" section="{section}">{chunk_body}</passage>}
</evidence>
## output_schema
{"type":"object","properties":{"faithfulness":{"type":"integer"},"relevance":{"type":"integer"},"completeness":{"type":"integer"},"precision":{"type":"integer"},"calibration":{"type":"integer"},"pass":{"type":"boolean"},"issues":{"type":"array","items":{"type":"string"}}},"required":["faithfulness","relevance","completeness","precision","calibration","pass","issues"],"additionalProperties":false}
