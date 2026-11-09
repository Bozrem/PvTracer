#ifndef PVTRACER_TYPES_H
#define PVTRACER_TYPES_H

#include <stdint.h>
#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Physical Constants and Board Reference Voltages */
#define PV_VREF_ADC_MV          2560.0f  /* 2.560 V ADC reference (Gain 1.024 from 2.500V ref) */
#define PV_VREF_DAC_MV          2500.0f  /* 2.500 V DAC reference */
#define PV_VBIAS_MV             250.0f   /* 0.250 V quiet analog measurement bias */
#define PV_VCOMP_MV             250.0f   /* 0.250 V compliance booster rail */

/* Safety & Trip Thresholds (STATE-02, ENV-01) */
#define PV_PEROVSKITE_MAX_I_MA  3.5f     /* Maximum Perovskite sink current trip limit */
#define PV_TANDEM_MAX_I_MA      20.0f    /* Maximum Tandem sink current trip limit */

/* Proposal P3 MPPT Parameter Baseline */
#define PV_PEROVSKITE_STEP_MV   5.0f     /* 5 mV Perovskite step size */
#define PV_TANDEM_STEP_MV       20.0f    /* 20 mV Tandem step size */
#define PV_MPPT_BASE_INTERVAL_MS 1000    /* 1.0 s baseline interval */
#define PV_MPPT_FAST_INTERVAL_MS 100     /* 100 ms fast interval */
#define PV_MPPT_DELTA_I_THRESH   0.05f   /* 5% relative delta I threshold */
#define PV_MPPT_DWELL_COUNT      5       /* 5 stable samples before returning to baseline */

/* ACQ-01 / ACQ-02 Sweep Timing */
#define PV_SWEEP_POINTS          60      /* 60 points per IV curve */
#define PV_SWEEP_MAX_TIME_MS     100     /* 100 ms total sweep time */
#define PV_WATCHDOG_TIMEOUT_MS   250     /* 250 ms maximum sweep duration watchdog (STATE-02) */

/* Analog Network Resistors and Gains */
#define PV_R1_OHM                499000.0f /* Input resistor 499 kOhm */
#define PV_R2_P_OHM              698000.0f /* Perovskite feedback resistor 698 kOhm */
#define PV_R2_T_OHM              174000.0f /* Tandem feedback resistor 174 kOhm */
#define PV_GAIN_P                (PV_R2_P_OHM / PV_R1_OHM) /* ~1.3988 */
#define PV_GAIN_T                (PV_R2_T_OHM / PV_R1_OHM) /* ~0.3487 */
#define PV_RSHUNT_P_OHM          3.01f   /* Perovskite shunt resistor 3.01 Ohm */
#define PV_RSHUNT_T_OHM          0.511f  /* Tandem shunt resistor 0.511 Ohm */
#define PV_INA_GAIN              200.0f  /* INA190A4 gain (200 V/V) */

typedef enum {
    CHANNEL_PEROVSKITE = 0,
    CHANNEL_TANDEM     = 1
} pv_channel_t;

typedef enum {
    STATE_IDLE      = 0,
    STATE_HOLD      = 1,
    STATE_PRE_RAMP  = 2,
    STATE_SWEEP     = 3,
    STATE_POST_RAMP = 4,
    STATE_FAULT     = 5
} pv_state_t;

typedef enum {
    FAULT_NONE             = 0,
    FAULT_SWEEP_TIMEOUT    = 1,
    FAULT_OVERCURRENT      = 2,
    FAULT_COMM_LOSS        = 3,
    FAULT_DUPLICATE_SWEEP  = 4,
    FAULT_SPI_ERROR        = 5
} pv_fault_t;

typedef struct {
    uint16_t raw_voltage;
    uint16_t raw_current;
    float voltage_mv;
    float current_ma;
    bool valid;
} pv_measurement_t;

#ifdef __cplusplus
}
#endif

#endif /* PVTRACER_TYPES_H */
