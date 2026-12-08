# Task taxonomy

A cell combines one information family with one operation. The first digit identifies the family and the second digit identifies the operation. Each cell contributes 50 of the 1,250 benchmark records. The examples below are original questions from the training split, paired with a public source. Look up the same cell in the [25-record preview](../data/sample_preview.jsonl) for its complete reference program and stored answer.

## 1. Identity and type

| Cell | Operation | Definition | Example question | IFC source |
|---|---|---|---|---|
| Cell 1.1 | Fact retrieval | Read an element’s IFC class, type, name or identifier. | Oi, what specific type or class is 2S7nIm7pvBthAHaPVMoDpD? | `fantasy_office_building_1_arc.ifc` |
| Cell 1.2 | Verification | Check a proposed class or type assignment. | Is 24YqB7RIbEbBx6hDb4FtYl an IfcRailing? | `molio_arc.ifc` |
| Cell 1.3 | Comparison | Compare identity or classification for two elements. | Are 3OV$_oDHn4pvTG9M8eJ748 and 227lKClRH6Yu4knv3rn8sd the same construction type? | `samuel_macalister_sample_house_mep.ifc` |
| Cell 1.4 | Aggregation and counting | Count entities of a requested class. | How many sites are in the model? | `fzk_house_arc.ifc` |
| Cell 1.5 | Listing and filtering | Enumerate entities that match a class or type. | Pull up all the IfcSite instances. | `samuel_macalister_sample_house_arc.ifc` |

## 2. Geometry and quantity

| Cell | Operation | Definition | Example question | IFC source |
|---|---|---|---|---|
| Cell 2.1 | Fact retrieval | Read a dimension or quantity for one element. | Area for 23NwekTZP52g8Rswy$C86L? | `ac20_arc.ifc` |
| Cell 2.2 | Verification | Test whether a measured quantity meets a numeric threshold. | Hey, is 1xlLX8Zrj9wAZCni6ROM5N about 1.0 wide? | `ac20_arc.ifc` |
| Cell 2.3 | Comparison | Compare geometric measurements across elements. | Which of 3jjW3rL656ex34Gws22EfM and 2ACmFFQhT1Ouf0x4YRUh9m is taller? | `fzk_house_arc.ifc` |
| Cell 2.4 | Aggregation and counting | Sum a named quantity across members of a specified IFC class. | Sum the Width across all IfcBeam elements, including 0LaNcsg6n699Si$u$$QVvx. | `molio_arc.ifc` |
| Cell 2.5 | Listing and filtering | List element identifiers for a specified class whose quantity exceeds a threshold. | Pull up all the IfcSpace elements where the NetWallArea is more than 33.78. | `ac20_arc.ifc` |

## 3. Semantic properties

| Cell | Operation | Definition | Example question | IFC source |
|---|---|---|---|---|
| Cell 3.1 | Fact retrieval | Read an attribute, property-set value, material or surface color. | Slope for 0E1S5iuafB2fvzLlsPnSFm? | `fantasy_hotel_2_arc.ifc` |
| Cell 3.2 | Verification | Test an attribute or property value. | Is 2lEcDW65b3OuJ8gG6PjuTE external? | `sixty5_arc.ifc` |
| Cell 3.3 | Comparison | Compare semantic properties across elements. | Do 1$MucpoSPFJ6lRdIPpGu2i and 1CE12G14d8x11md9NuzdPh match in color? | `sixty5_kitchen.ifc` |
| Cell 3.4 | Aggregation and counting | Count entities with a given property or summarize property values. | How many doors are external? | `smiley_west_arc.ifc` |
| Cell 3.5 | Listing and filtering | List elements that meet a semantic property condition. | Pull up all the elements where the 'NumberOfStoreys' is set to 4. | `dental_clinic_str.ifc` |

## 4. Construction relations

| Cell | Operation | Definition | Example question | IFC source |
|---|---|---|---|---|
| Cell 4.1 | Fact retrieval | Retrieve the target of a construction relationship. | Which component nests with 0E$rluH7j4yOOK5X0dZZLR, and what is its GlobalId? | `city_house_munich_arc.ifc` |
| Cell 4.2 | Verification | Test whether a construction relationship exists. | Does 10C_rblBX0hgjaxWsauGa$ have a 'NESTS' connection? | `digital_hub_ventilation.ifc` |
| Cell 4.3 | Comparison | Compare counts of a specified construction relationship for two elements. | Does elementA("GlobalId": "30y3yk_r9CtwL0o5iWN7hD") have more NESTS connections than elementB("GlobalId": "2XzRV2Q$r8JeZZJICY2YNf")? | `fantasy_hotel_1_arc.ifc` |
| Cell 4.4 | Aggregation and counting | Count linked entities or relations. | How many openings has 1o6iSxmUv8P91r$iXVGWW4 got? | `4351_arc.ifc` |
| Cell 4.5 | Listing and filtering | Enumerate elements linked through a specified relation. | Pull up everything tied to 30y3yk_r9CtwL0o5iWN7Cf through the 'NESTS' relation. | `fantasy_hotel_1_arc.ifc` |

## 5. Spatial containment

| Cell | Operation | Definition | Example question | IFC source |
|---|---|---|---|---|
| Cell 5.1 | Fact retrieval | Find the spatial parent or location of an element. | Where is 3sh7whqTvD$RO_RKpqNHR3 located? | `smiley_west_arc.ifc` |
| Cell 5.2 | Verification | Check whether an element belongs to a specified spatial container. | Is 20VC9$$Zr7UPz1DvE0GdEi contained in the spatial structure 3krrpJBfL2SBWSONoQ68Xx? | `ac20_arc.ifc` |
| Cell 5.3 | Comparison | Check whether two elements share the same spatial container. | Are 0BTBFw6f90Nfh9rP1dlXr2 and 0BTBFw6f90Nfh9rP1dl_39 in the same spatial structure? | `duplex_arc.ifc` |
| Cell 5.4 | Aggregation and counting | Count elements or boundary relationships associated with a spatial entity. | Would you kindly confirm how many space boundaries are associated with 0Lt8gR_E9ESeGH5uY_g9e9? | `fzk_house_arc.ifc` |
| Cell 5.5 | Listing and filtering | List members of a spatial container or hierarchy. | Need all the assets grouped under 2duxTcnAX2VBsS_xAp6Aax. | `sixty5_arc.ifc` |
