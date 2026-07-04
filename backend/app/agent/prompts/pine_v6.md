# Pine Script v6 reference

Authoritative reference for all generated Pine Script code. Always target v6 syntax exactly as described here.

## 1. Version & declaration

- Line 1 of every script must be the comment `//@version=6`. Without it, the compiler assumes v1.
- Line 2 (first statement) must be exactly one of `indicator()`, `strategy()`, or `library()`. Never more than one.

```pine
//@version=6
indicator("My Indicator", shorttitle="MI", overlay=true, max_bars_back=500,
     max_lines_count=500, max_labels_count=500, max_boxes_count=500)
```

```pine
//@version=6
strategy("My Strategy", overlay=true,
     initial_capital=10000,
     default_qty_type=strategy.percent_of_equity, default_qty_value=100,
     commission_type=strategy.commission.percent, commission_value=0.05,
     slippage=2,                       // in ticks (int)
     pyramiding=0,                     // max entries in same direction (0 = one)
     process_orders_on_close=false,    // true = fill at this bar's close instead of next bar's open
     calc_on_every_tick=false)         // realtime-only; does not affect historical bars
```

Key declaration params:
- `overlay=true` draws on the price chart; `false` (default) gets its own pane.
- `max_bars_back=N` sets the historical buffer for `[]` references (use when you get "references too many bars back" errors).
- `default_qty_type`: `strategy.fixed` (contracts/shares), `strategy.cash`, or `strategy.percent_of_equity`; paired with `default_qty_value`.
- `commission_type`: `strategy.commission.percent`, `.cash_per_contract`, or `.cash_per_order`.
- `timeframe=` / `timeframe_gaps=` on `indicator()` enable multi-timeframe rendering of the whole script.
- `dynamic_requests=true` is the v6 default (see §3).

## 2. Type system

Every value has a type (`int`, `float`, `bool`, `color`, `string`, plus drawing/collection types `line`, `label`, `box`, `table`, `polyline`, `array<T>`, `matrix<T>`, `map<K,V>`) and a qualifier, weakest→strongest:

`const` (known at compile time) → `input` (known at input-time) → `simple` (known on bar 0, same for all bars) → `series` (can change every bar).

- A parameter requiring a weaker qualifier rejects stronger ones: e.g. `ta.sma(close, length)` needs `simple int length` in some overloads — passing a `series int` computed from price fails with "series where simple expected". Fix: derive lengths from inputs/constants, not from series values (or use functions that accept series lengths, e.g. `ta.sma` does accept series length in v6, but `ta.ema`, `ta.rsi`, `ta.atr` and other recursive filters require `simple int`).
- Type is inferred at first assignment: `x = close` makes `x` a `series float` forever.

Variable declaration:
- `x = expr` declares; `x := expr` reassigns an already-declared mutable variable. Using `:=` on an undeclared name is a compile error.
- `var float x = 0.0` — initialized once on the first bar, value persists bar-to-bar (does not reset each bar). Standard tool for counters, state flags, persistent drawings.
- `varip float x = 0.0` — persists across realtime ticks within a bar (intrabar state). Use only for realtime tick logic; behaves like `var` on historical bars, so it makes backtests diverge from realtime.

`na` handling:
- `na` is typeless; an initialization with it needs an explicit type: `float stopPrice = na`, `var line myLine = na`.
- Test with `na(x)`; replace with `nz(x)` (→0) or `nz(x, y)` (→y). Never compare `x == na` — it is a compile error in v6; use `na(x)`.
- In v6 `bool` values can never be `na` — they are always `true` or `false` (see §3).

User-defined functions, methods, and types:

```pine
// Function: `=>` + 4-space-indented body; last expression is the return value (tuples allowed).
zscore(src, len) =>
    m = ta.sma(src, len)
    s = ta.stdev(src, len)
    s == 0 ? 0.0 : (src - m) / s

// Each *call site* of a function containing ta.*/history gets its own independent history buffer.
// Method (first param's type gets the method):
method last(array<float> a) =>
    array.get(a, -1)

// User-defined type (fields need explicit types; construct with .new()):
type TradePlan
    float entry
    float stop
    int   barIdx = 0
var TradePlan plan = na
plan := TradePlan.new(close, low, bar_index)
```

## 3. v6 changes from v5 (exact)

- **Dynamic requests**: `request.security()` (and other `request.*`) accept `series string` symbol/timeframe arguments; `dynamic_requests=true` is the default. Requests may be made inside conditional branches and loops.
- **Booleans are never `na`**: `bool` variables can't hold `na`; `na` passed where bool expected becomes `false`. Implicit int/float→bool casting was removed — write `if volume > 0`, not `if volume`.
- **Lazy (short-circuit) `and`/`or`**: the right operand is only evaluated when needed. Faster, but function calls with history/side effects inside the right operand may not execute on every bar — hoist calls like `ta.*` out of conditions into their own variables.
- **Negative array indexing**: `array.get(a, -1)` returns the last element (`-2` second-to-last, etc.) in `array.get/set/insert/remove`.
- **Integer division truncates**: `int / int` now returns `int` (v5 returned float). Write `7 / 2.0` or `float(x) / y` when a float result is needed.
- **`na` comparisons banned**: `x == na` / `x != na` are compile errors; use `na(x)` / `not na(x)`.
- **Strategy defaults**: `margin_long`/`margin_short` default to 100 (position size capped by available equity); strategies support far more trades (~9000) before trimming oldest.
- Everything from v5 stays: namespaced built-ins (`ta.*`, `math.*`, `str.*`, `request.*`), `switch`, `method`, user-defined types (`type` keyword), libraries.

## 4. Legacy → v6 migration table (most common LLM mistakes)

| Legacy (v3/v4)                          | v6 |
|-----------------------------------------|----|
| `study(...)`                            | `indicator(...)` |
| `security(sym, tf, expr)`               | `request.security(sym, tf, expr)` |
| `sma(x, n)` / `ema` / `rma` / `wma`     | `ta.sma(x, n)` / `ta.ema` / `ta.rma` / `ta.wma` |
| `rsi(x, n)`, `atr(n)`, `cci`, `mfi`     | `ta.rsi(x, n)`, `ta.atr(n)`, `ta.cci`, `ta.mfi` |
| `crossover(a, b)` / `crossunder` / `cross` | `ta.crossover(a, b)` / `ta.crossunder` / `ta.cross` |
| `highest(n)` / `lowest(n)`              | `ta.highest(n)` / `ta.lowest(n)` (or `ta.highest(src, n)`) |
| `change(x)`, `stdev(x, n)`, `sum`, `cum`| `ta.change(x)`, `ta.stdev(x, n)`, `math.sum(x, n)`, `ta.cum(x)` |
| `valuewhen`, `barssince`, `pivothigh`   | `ta.valuewhen`, `ta.barssince`, `ta.pivothigh` |
| `vwap`, `tr`, `sar`, `linreg`, `mom`, `roc` | `ta.vwap`, `ta.tr`, `ta.sar`, `ta.linreg`, `ta.mom`, `ta.roc` |
| `abs`, `max`, `min`, `round`, `floor`, `pow`, `sqrt`, `log`, `exp`, `avg` | `math.abs`, `math.max`, ... `math.avg` |
| `tostring(x)` / `tonumber(s)`           | `str.tostring(x)` / `str.tonumber(s)` |
| `input(1.0, type=input.float)` / `input(defval, "t", input.integer)` | `input.float(1.0, "t")`, `input.int(...)`, `input.bool`, `input.string`, `input.source`, `input.timeframe`, `input.color`, `input.symbol`, `input.session`, `input.price`, `input.time` |
| `color=red`, `color.red, transp=80`     | `color=color.new(color.red, 80)` (`transp=` removed) |
| `iff(cond, a, b)`                       | `cond ? a : b` |
| `na(x) ? y : x`                         | `nz(x, y)` |
| `rising`, `falling`                     | `ta.rising`, `ta.falling` |
| `strategy.exit(..., when=cond)`         | wrap in `if cond` (`when=` removed) |
| `plot(x, transp=50)`                    | put transparency in the color: `color.new(c, 50)` |

Never emit a bare legacy name (`sma`, `rsi`, `crossover`, `security`, `tostring`, `study`, `iff`) — they do not exist in v6.

## 5. Core namespaces cheat sheet

### ta.* (all return series; call on every bar at global scope when possible)
```pine
ta.sma(source, length)              ta.ema(source, simple int length)
ta.rma(source, length)              ta.wma(source, length)      ta.hma(source, length)
ta.rsi(source, length)              ta.atr(length)              ta.tr(handle_na)
ta.stdev(source, length)            ta.variance(source, length)
ta.highest(source, length)          ta.lowest(source, length)   // 1-arg forms use high/low
ta.highestbars(source, length)      ta.change(source[, length]) ta.mom / ta.roc(source, length)
ta.crossover(a, b)  ta.crossunder(a, b)  ta.cross(a, b)          // return bool
ta.barssince(condition)             ta.valuewhen(condition, source, occurrence)
ta.pivothigh(source, leftbars, rightbars)   ta.pivotlow(...)     // na until confirmed, value is `rightbars` bars late
ta.cum(source)                      ta.linreg(source, length, offset)
ta.vwap                              ta.obv                      // built-in variables
[macd, signal, hist] = ta.macd(close, 12, 26, 9)
[middle, upper, lower] = ta.bb(close, 20, 2)
[st, dir] = ta.supertrend(factor, atrPeriod)   // dir: -1 = uptrend, 1 = downtrend
```
Rule: `ta.*` calls maintain internal history — call them unconditionally every bar (assign to a variable at global scope), then use the variable inside `if`/ternaries. Calling them conditionally produces inconsistent values and a compiler warning.

### math.*
`math.abs, math.max(a, b, ...), math.min, math.avg, math.round(x[, precision]), math.floor, math.ceil, math.pow(b, e), math.sqrt, math.log, math.log10, math.exp, math.sign, math.sum(source, length), math.todegrees, math.toradians, math.random([min, max[, seed]])`

### str.*
`str.tostring(x[, format])` (e.g. `format.mintick`, `"#.##"`), `str.tonumber(s)`, `str.format("rsi={0,number,#.##}", r)`, `str.length, str.upper, str.lower, str.contains(s, sub), str.replace_all, str.split(s, sep), str.substring, str.startswith, str.endswith`

### request.*
```pine
request.security(symbol, timeframe, expression,
     gaps=barmerge.gaps_off, lookahead=barmerge.lookahead_off,
     ignore_invalid_symbol=false, calc_bars_count=na)
```
- `symbol`: usually `syminfo.tickerid`. `timeframe`: `""` = chart TF, `"60"`, `"D"`, `"W"`, or an `input.timeframe`.
- **Repainting warning**: on realtime bars, a naive `request.security(sym, "D", close)` returns the developing HTF bar's value, which changes tick-to-tick and looks perfect in backtests. The standard confirmed, non-repainting idiom:

```pine
htfClose = request.security(syminfo.tickerid, tf, close[1], lookahead=barmerge.lookahead_on)
```
(offset the series by `[1]` AND use `lookahead_on` — together they return the last *confirmed* HTF value with no future leak. Never use `lookahead_on` without the `[1]` offset: that is lookahead bias.)
- Multiple values in one call: `[h, l] = request.security(syminfo.tickerid, "D", [high, low])`.
- Also: `request.security_lower_tf(symbol, timeframe, expression)` → array of intrabar values.

### array.* / collections
```pine
a = array.new<float>(size, initial)   // or array.new_float, array.from(1.0, 2.0)
array.push(a, v)  array.pop(a)  array.get(a, i)  array.set(a, i, v)   // i may be negative in v6
array.size(a)  array.avg(a)  array.sum(a)  array.min(a)  array.max(a)
array.sort(a[, order.ascending])  array.slice  array.shift  array.unshift  array.clear
```
Maps: `m = map.new<string, float>()`, `map.put(m, k, v)`, `map.get(m, k)`. Matrices: `matrix.new<float>(rows, cols, fill)`.

### color.*
`color.new(baseColor, transp0to100)`, `color.rgb(r, g, b[, transp])`, `color.from_gradient(value, bottom, top, bottomColor, topColor)`, constants `color.red/green/blue/orange/purple/gray/white/black/teal/aqua/lime/fuchsia/maroon/navy/olive/silver/yellow`.

### Key built-in variables
- Price/volume: `open, high, low, close, volume, hl2, hlc3, ohlc4, hlcc4`. History with `[]`: `close[1]` = previous bar (offset must be non-negative int).
- `bar_index` (0-based bar number), `last_bar_index`.
- `barstate.isfirst / islast / ishistory / isrealtime / isconfirmed / isnew` — gate expensive drawing updates with `if barstate.islast`; confirm signals with `barstate.isconfirmed`.
- `syminfo.tickerid` (exchange-prefixed, use for `request.*`), `syminfo.ticker`, `syminfo.mintick`, `syminfo.pointvalue`, `syminfo.currency`, `syminfo.type`, `syminfo.timezone`, `syminfo.session`.
- `timeframe.period` (chart TF string), `timeframe.multiplier`, `timeframe.isintraday / isdaily / isweekly / ismonthly`, `timeframe.in_seconds(tf)`, `timeframe.change(tf)` (true on the first chart bar of a new `tf` bar — clean HTF-boundary detector).

### Time & sessions
- `time` = bar open (Unix ms), `time_close`, `timenow` (current time, realtime only meaningful).
- Calendar values of the bar open in the exchange timezone: `year, month, dayofmonth, dayofweek, hour, minute` (constants `dayofweek.monday` etc.).
- `timestamp("America/New_York", 2024, 1, 15, 9, 30)` → Unix ms; compare against `time` for date-range filters.
- Session filter idiom (`time()` overload returns `na` outside the session):

```pine
inSession = not na(time(timeframe.period, "0930-1600", "America/New_York"))
bgcolor(inSession ? na : color.new(color.gray, 95))
```

## 6. Strategy scripts

```pine
strategy.entry(id, direction, qty=na, limit=na, stop=na,
     oca_name="", oca_type=strategy.oca.none, comment="", alert_message="")
// direction: strategy.long or strategy.short. Market order if no limit/stop;
// limit= makes a limit order, stop= a stop order, both = stop-limit.
// Re-using an id reverses/modifies; entry() auto-reverses an opposite position.

strategy.exit(id, from_entry="", qty=na, qty_percent=na,
     profit=na, limit=na, loss=na, stop=na,          // profit/loss in ticks; limit/stop as prices
     trail_price=na, trail_points=na, trail_offset=na,
     oca_name="", comment="", alert_message="")
// Must be issued while the entry exists (typically every bar the position is open, or inside
// the same `if` as the entry). One exit can bracket with both stop= and limit= (OCO).

strategy.close(id, comment="", qty=na, qty_percent=na, alert_message="", immediately=false)
strategy.close_all(comment="")
strategy.cancel(id)   strategy.cancel_all()
```

Position state (all series):
- `strategy.position_size` — > 0 long, < 0 short, == 0 flat (units, not currency).
- `strategy.position_avg_price`, `strategy.opentrades`, `strategy.closedtrades`, `strategy.equity`, `strategy.netprofit`, `strategy.openprofit`, `strategy.initial_capital`.
- Per-trade info: `strategy.opentrades.entry_price(i)`, `strategy.closedtrades.profit(i)`, etc.

Sizing: prefer declaration defaults (`default_qty_type=strategy.percent_of_equity, default_qty_value=100`) or pass explicit `qty=` computed from `strategy.equity` and a stop distance for risk-based sizing. `qty` is contracts/shares even when defaults use percent.

Order timing: orders placed on bar N fill at the **open of bar N+1** by default. `process_orders_on_close=true` fills at bar N's close — use for close-based signals on daily bars or when replicating close-fill backtests; understand it is still slightly optimistic. `calc_on_every_tick=true` affects realtime only and makes realtime diverge from the backtest — avoid for backtested strategies.

`pyramiding=N` in `strategy()` caps same-direction entries; entries beyond it are silently ignored (this is the usual reason "my entry didn't fire").

Canonical ATR-stop, risk-sized entry block:

```pine
fastMa   = ta.ema(close, fastLen)
slowMa   = ta.ema(close, slowLen)
atrValue = ta.atr(atrLen)                       // computed unconditionally, global scope
longCond = ta.crossover(fastMa, slowMa)

if longCond and strategy.position_size == 0
    stopPrice = close - stopAtrMult * atrValue
    riskCash  = strategy.equity * riskPct / 100
    qty       = riskCash / (close - stopPrice)
    strategy.entry("L", strategy.long, qty=qty)
    strategy.exit("L-x", from_entry="L", stop=stopPrice,
         limit=close + rrMult * (close - stopPrice))

if strategy.position_size > 0 and ta.crossunder(fastMa, slowMa)
    strategy.close("L", comment="MA flip")
```

Account-level risk guards (global scope, evaluated once):
`strategy.risk.max_drawdown(value, type)`, `strategy.risk.max_intraday_loss(value, type)` (type: `strategy.percent_of_equity` or `strategy.cash`), `strategy.risk.max_cons_loss_days(count)`, `strategy.risk.allow_entry_in(strategy.direction.long)`.

## 7. Plotting & visuals

```pine
plot(series, title="", color=color.blue, linewidth=1, style=plot.style_line)
// styles: plot.style_line, _stepline, _histogram, _columns, _area, _circles, _cross, _linebr
plotshape(condition, title="", style=shape.triangleup, location=location.belowbar,
     color=color.green, size=size.small, text="")
plotchar(condition, title="", char="•", location=location.abovebar, color=color.red)
bgcolor(condition ? color.new(color.green, 90) : na)
barcolor(condition ? color.orange : na)
h = hline(70, "OB", color=color.gray, linestyle=hline.style_dashed)
fill(plot1, plot2, color=color.new(color.blue, 90))   // two plot IDs or two hline IDs
```

**CRITICAL scope rule**: `plot`, `plotshape`, `plotchar`, `plotbar`, `plotcandle`, `bgcolor`, `barcolor`, `hline`, `fill`, `alertcondition`, and `indicator`/`strategy` **must be at global scope**. They cannot appear inside `if`, `for`, `while`, or function bodies. Make the *series or color* conditional instead:

```pine
// WRONG:  if showMa
//             plot(ma)
plot(showMa ? ma : na, "MA", color=color.blue)                 // conditional value
plot(ma, "MA", color=showMa ? color.blue : na)                 // or conditional color
plotshape(longSignal, style=shape.triangleup, location=location.belowbar)  // bool series
```

Dynamic drawings (`line.new`, `label.new`, `box.new`, `table.new`) *are* allowed in local scopes; manage their count (default 50 kept, max 500 via `max_lines_count=` etc.) and reuse handles stored in `var` variables.

```pine
line.new(x1, y1, x2, y2, xloc=xloc.bar_index, extend=extend.none,
     color=color.blue, style=line.style_solid, width=1)          // xloc.bar_time for time coords
label.new(x, y, text="", style=label.style_label_down, color=color.blue,
     textcolor=color.white, size=size.normal)
box.new(left, top, right, bottom, border_color=color.blue, bgcolor=color.new(color.blue, 90))
// Update in place instead of re-creating: line.set_xy2(ln, bar_index, y),
// label.set_text / label.set_xy, box.set_right. Delete with line.delete(ln) etc.

// Table pattern — create once, populate on the last bar only:
var table t = table.new(position.top_right, 2, 2, bgcolor=color.new(color.black, 80))
if barstate.islast
    table.cell(t, 0, 0, "ATR", text_color=color.white)
    table.cell(t, 1, 0, str.tostring(atrValue, format.mintick), text_color=color.white)
```

## 8. Common compile errors & fixes

- **"Undeclared identifier"** for `sma`/`rsi`/`security` etc. → missing namespace; see §4 table.
- **`:=` on undeclared variable** ("Could not find function or function reference") → first assignment must use `=` (or `var x = ...`); `:=` only reassigns.
- **"Cannot modify global variable in function scope"** → functions can't `:=` globals; return the value instead.
- **"Cannot use a mutable variable as an argument of the security function"** → wrap the logic in a user-defined function and pass that expression to `request.security`, or restructure without `:=`.
- **Line continuation**: a wrapped statement's continuation lines must be indented *more than* the first line but by an amount that is **not a multiple of 4** (a multiple of 4 makes the parser read it as a new local block). Convention: continue with an odd indent such as 5 spaces or ` ` + 4.
- **Local blocks** (`if`/`for`/`while`/`switch` bodies, function bodies) must be indented exactly 1 tab or 4 spaces relative to the opening statement. Mixed/wrong indent → "Syntax error at input".
- **One statement per line.** No `;`-chaining of statements.
- **"series where simple/const expected"** → the arg (usually a `length` or a declaration/`input` parameter) can't depend on price/series data. Use inputs or constants; for adaptive lengths pick functions that accept series lengths (`ta.sma`, `ta.highest`) or compute manually.
- **"Cannot call 'plot' from a local scope"** → see §7.
- **"The function should be called on each calculation"** warning → `ta.*`/`request.*` inside `if` or after a lazy `and`/`or`; hoist to global scope.
- **Bool errors in v6**: `if myFloat` is illegal (no implicit cast) → `if myFloat != 0`; `bool b = na` is illegal.
- **"references too many bars back"** → raise `max_bars_back` in the declaration or `max_bars_back(variable, N)`.
- **`alertcondition` message must be a `const string`** — no `str.format`/series concatenation; use `{{close}}`-style placeholders instead, or switch to `alert()` for dynamic text.
- **"Mismatched input ... expecting 'end of line'"** → usually a stray character, unclosed paren/bracket, or a continuation line indented as a multiple of 4.
- **History on expressions needs parens**: `(a + b)[1]` — bare `a + b[1]` offsets only `b`.
- Ternary branches must be type-compatible; use an explicit `float(na)` / `na` with a declared type when mixing with `na`.
- Drawing-object arguments: many drawing params (`style=`, `location=`, `size=` in `plotshape`) require `const` values — you cannot pick `shape.triangleup` vs `shape.triangledown` via ternary; use two `plotshape` calls with complementary bool conditions.

## 9. Structure & style

Canonical script order:
```pine
//@version=6
indicator(...)                       // 1. declaration
// 2. inputs (grouped)
grp = "Signal"
len    = input.int(14, "Length", minval=1, group=grp)
src    = input.source(close, "Source", group=grp)
useHtf = input.bool(false, "Use HTF filter", group=grp, inline="htf")
htf    = input.timeframe("D", "", group=grp, inline="htf")
// 3. calculations (all ta.*/request.* at global scope)
// 4. strategy orders / signal logic
// 5. plots & drawings
// 6. alerts
```

- Group related inputs with `group=`, put pairs on one row with `inline=`, document with `tooltip=`.
- `input.string` with fixed choices: `mode = input.string("EMA", "MA Type", options=["EMA", "SMA", "HMA"])`, then `switch mode` to select.
- Alerts: `alertcondition(cond, title="Long", message="Long on {{ticker}} {{interval}}")` creates a selectable alert in indicators (must be global scope; message is a const string with `{{placeholder}}` support). `alert(str.format("RSI={0}", r), alert.freq_once_per_bar_close)` fires dynamic-message alerts from local scopes and is the only alert mechanism strategies should embed in order `alert_message=` or call directly.
- Constants in `UPPER_SNAKE` or clearly named; no magic numbers for lengths/thresholds — make them inputs.
- Prefer `switch` over chained ternaries for 3+ branches; use tuple destructuring `[a, b] = f()` for multi-value built-ins.

Control-flow syntax (all bodies indented 4 spaces; `if`/`switch` are expressions and can return values):

```pine
ma = switch mode
    "EMA" => ta.ema(src, len)
    "HMA" => ta.hma(src, len)
    =>       ta.sma(src, len)         // default branch

sumHi = 0.0
for i = 0 to len - 1                  // inclusive bounds; also: for [i, v] in myArray
    sumHi += high[i]

while condition                        // must provably terminate
    ...
```

## 10. Backtest honesty

TradingView strategy results are systematically optimistic unless you counteract these defaults:

- **OHLC path assumption**: the engine sees only O/H/L/C per bar and assumes a simple intrabar path. It cannot know whether the high or the low printed first, so stop-and-target-in-same-bar outcomes are guesses. Enable the **bar magnifier** (`use_bar_magnifier=true` in `strategy()`, Premium+ plans) to fill using lower-timeframe data — better, still not tick data.
- **Limit orders are assumed filled** whenever price touches the limit level — no queue position, no partial fills, no adverse selection. Real limit fills at the extreme of a bar frequently would not have happened. Treat limit-heavy (mean-reversion) strategy results as an upper bound.
- **Stops assume fill at the stop price** (except gaps through the level at bar open). Real slippage on stops in fast markets is worse.
- **Always set costs**: never report results with `commission_value=0` and `slippage=0`. Minimum honest baseline: realistic `commission_type`/`commission_value` for the venue plus `slippage` of at least 1–2 ticks per side; more for illiquid symbols or market orders on fast timeframes.
- **Repainting**: any `request.security` without the confirmed idiom (§5), any signal using the current bar's unconfirmed values with `calc_on_every_tick`, or `varip` state, makes backtest ≠ realtime. Confirm signals on bar close (`barstate.isconfirmed`) when in doubt.
- Distrust results with very few trades, profit concentrated in one outlier trade, or performance that collapses when `process_orders_on_close` is toggled off — that toggle flipping profitability is a sign the edge is fill-timing artifact, not signal.
