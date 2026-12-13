#ifndef NVS_CONFIG_H
#define NVS_CONFIG_H

#include <stdbool.h>

#include "esp_structs.h"

/**
 * @brief Validates that all required operational NVS fields are populated.
 */
bool nvsConfigIsValid(const ProvisionedConfig* cfg);

/**
 * @brief Loads persisted provisioning data from NVS namespace "unoq_cfg".
 * @param out_cfg Pointer to ProvisionedConfig struct to populate.
 * @return true if valid operational provisioning exists in NVS, false otherwise.
 */
bool nvsConfigLoad(ProvisionedConfig* out_cfg);

/**
 * @brief Persists onboarding credentials & topics into NVS namespace "unoq_cfg".
 * @param cfg Pointer to valid ProvisionedConfig to save.
 * @return true if saved cleanly, false otherwise.
 */
bool nvsConfigSave(const ProvisionedConfig* cfg);

/**
 * @brief Clears NVS namespace "unoq_cfg" for factory re-provisioning.
 */
bool nvsConfigClear(void);

#endif  // NVS_CONFIG_H
