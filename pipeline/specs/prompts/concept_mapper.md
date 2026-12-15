# role: concept_mapper   model: models.planner
## instructions
You align terms from several studies of the same hypothesis to shared concepts, so that their graphs can be linked:
"{hypothesis}"
Shared concepts (use these ids exactly):
- disturbance: human-caused alteration of the ecosystem (habitat modification, impoundment, pollution, land use, nutrient load, urbanisation, dams)
- invasion_success: occurrence, abundance, richness, spread or trend of non-native species
- propagule_pressure: introduction effort or dispersal opportunity (boat traffic, landings, proximity to invaded sites, connectivity)
- habitat_suitability: abiotic or biotic suitability of the habitat for the invader, independent of disturbance
- biotic_interaction: effects of other species (facilitation, competition, predation, co-occurrence)
- biotic_resistance: resistance of the resident community to invasion
- native_biodiversity: richness, abundance or composition of native species
- other: none of the above (give a reason)
For each input term return: a short label (2-5 words, the study's terminology) and the concept id. Map by meaning, not by word overlap. A term may only map to one concept; pick the one the study uses it for (e.g. "boat landings" used as a covariate for introduction effort -> propagule_pressure).
## input
<terms>
{for each: - id: {term_id} | study: {doc_id} | field: {field} | text: {term_text}}
</terms>
## output_schema
{"type":"object","properties":{"terms":{"type":"array","items":{"type":"object","properties":{"term_id":{"type":"string"},"short_label":{"type":"string"},"concept":{"type":"string","enum":["disturbance","invasion_success","propagule_pressure","habitat_suitability","biotic_interaction","biotic_resistance","native_biodiversity","other"]},"reason":{"type":"string"}},"required":["term_id","short_label","concept","reason"],"additionalProperties":false}}},"required":["terms"],"additionalProperties":false}
