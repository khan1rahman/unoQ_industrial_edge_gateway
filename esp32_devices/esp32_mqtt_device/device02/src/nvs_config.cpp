#include "nvs_config.h"

#include <Preferences.h>
#include <string.h>

static constexpr const char* NVS_NAMESPACE = "unoq_cfg";

bool nvsConfigIsValid(const ProvisionedConfig* cfg) {
    if (cfg == nullptr || !cfg->provisioned) {
        return false;
    }

    return (cfg->mqtt_user[0] != '\0') &&
           (cfg->mqtt_pass[0] != '\0') &&
           (cfg->t_heartbeat[0] != '\0') &&
           (cfg->t_status[0] != '\0') &&
           (cfg->t_uplink[0] != '\0') &&
           (cfg->t_downlink[0] != '\0') &&
           (cfg->hb_timeout_s > 0U);
}

bool nvsConfigLoad(ProvisionedConfig* out_cfg) {
    if (out_cfg == nullptr) {
        return false;
    }

    memset(out_cfg, 0, sizeof(*out_cfg));

    Preferences prefs;
    if (!prefs.begin(NVS_NAMESPACE, true)) {
        return false;
    }

    out_cfg->provisioned = prefs.getBool("provisioned", false);
    prefs.getString("mqtt_user", out_cfg->mqtt_user, sizeof(out_cfg->mqtt_user));
    prefs.getString("mqtt_pass", out_cfg->mqtt_pass, sizeof(out_cfg->mqtt_pass));
    prefs.getString("t_heartbeat", out_cfg->t_heartbeat, sizeof(out_cfg->t_heartbeat));
    prefs.getString("t_status", out_cfg->t_status, sizeof(out_cfg->t_status));
    prefs.getString("t_uplink", out_cfg->t_uplink, sizeof(out_cfg->t_uplink));
    prefs.getString("t_downlink", out_cfg->t_downlink, sizeof(out_cfg->t_downlink));
    out_cfg->hb_timeout_s = prefs.getULong("hb_timeout_s", 0U);

    prefs.end();

    if (!nvsConfigIsValid(out_cfg)) {
        memset(out_cfg, 0, sizeof(*out_cfg));
        return false;
    }

    return true;
}

bool nvsConfigSave(const ProvisionedConfig* cfg) {
    if (!nvsConfigIsValid(cfg)) {
        return false;
    }

    Preferences prefs;
    if (!prefs.begin(NVS_NAMESPACE, false)) {
        return false;
    }

    const bool ok =
        (prefs.putString("mqtt_user", cfg->mqtt_user) > 0U) &&
        (prefs.putString("mqtt_pass", cfg->mqtt_pass) > 0U) &&
        (prefs.putString("t_heartbeat", cfg->t_heartbeat) > 0U) &&
        (prefs.putString("t_status", cfg->t_status) > 0U) &&
        (prefs.putString("t_uplink", cfg->t_uplink) > 0U) &&
        (prefs.putString("t_downlink", cfg->t_downlink) > 0U) &&
        (prefs.putULong("hb_timeout_s", cfg->hb_timeout_s) > 0U) &&
        (prefs.putBool("provisioned", true) > 0U);

    prefs.end();
    return ok;
}

bool nvsConfigClear(void) {
    Preferences prefs;
    if (!prefs.begin(NVS_NAMESPACE, false)) {
        return false;
    }
    const bool cleared = prefs.clear();
    prefs.end();
    return cleared;
}
