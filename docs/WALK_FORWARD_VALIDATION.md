# Walk-forward validation

The walk-forward splitter creates chronological train, validation, and test
windows. It never shuffles observations. Rolling mode advances all windows;
anchored mode keeps the training start at the first observation and expands
the training window.

## Embargo gaps

Set embargo_size to a non-negative number of observations to leave unused
between train and validation, and between validation and test. For example,
train=100, embargo=5, validation=20, embargo=5, test=20 uses 150
observations per fold, while only 140 are assigned to a data partition.

Embargo gaps are useful when labels or features overlap a forward horizon.
They reduce adjacency leakage but do not replace purging overlapping labels,
checking feature availability timestamps, or ensuring that model fitting uses
only the training partition. The splitter does not fit models or tune strategy
parameters.

All window sizes and step_size must be positive integers. embargo_size may be
zero. Bars must belong to one symbol and have strictly increasing timestamps.
