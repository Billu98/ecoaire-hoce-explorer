# role: query_planner   model: models.planner
## instructions
You plan retrieval for extracting one field group from one scientific paper.
You receive the canonical hypothesis, the field group's specification, and the paper's title and abstract.
For each field that has `subqueries` in the spec, return 2-4 search queries that would find the passages, tables or figure captions in THIS paper that answer the field.
Rules:
- Start from the spec's subqueries; rewrite them with the paper's own terminology from the title and abstract (taxa, variables, ecosystem names).
- Each query is short (5-15 words) and targets one fact.
- Do not answer the field. Do not invent terms that do not appear in the title, the abstract or the spec.
- Fields with `derived_from` and no `subqueries` get an empty list.
Return JSON matching the schema.
## input
<hypothesis>{hypothesis}</hypothesis>
<field_group>{group_spec_yaml}</field_group>
<paper>
title: {title}
abstract: {abstract}
</paper>
## output_schema
{"type":"object","properties":{"queries":{"type":"object","additionalProperties":{"type":"array","items":{"type":"string"}}}},"required":["queries"],"additionalProperties":false}
