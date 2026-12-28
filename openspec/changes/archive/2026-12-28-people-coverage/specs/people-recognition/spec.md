# Spec Delta

## MODIFIED Requirements

### Requirement: Optional and separate from the selection
Without the model files, everything except People and People Coverage SHALL work as before. Running People SHALL NOT change tiers, groups of similar photos, scores or the standard selection. The selection SHALL take people into account only if the user switches People Coverage on.

#### Scenario: Not installed
- **WHEN** the user opens People and the model files are not installed
- **THEN** the page explains which command installs them, and starts no download

#### Scenario: Damaged model file
- **WHEN** a model file is incomplete or was changed
- **THEN** People doesn't use it and explains how to install it again

#### Scenario: Same selection
- **WHEN** the same folder is ranked before and after running People, without People Coverage
- **THEN** the TOP N is the same
