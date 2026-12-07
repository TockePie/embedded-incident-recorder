#include "ao_all.h"
#include "services/cli_service.h"
#include "bsp/diag_uart.h"

Q_DEFINE_THIS_MODULE("console_ao")

typedef struct {
    QActive super;
    QTimeEvt pollEvt;
} ConsoleAO;

static ConsoleAO l_console;
QActive * const AO_Console = &l_console.super;

static QState ConsoleAO_initial(ConsoleAO * const me, void const * const par);
static QState ConsoleAO_active(ConsoleAO * const me, QEvt const * const e);

void ConsoleAO_ctor(void)
{
    ConsoleAO * const me = &l_console;
    Q_REQUIRE(me != (ConsoleAO *)0);

    QActive_ctor(&me->super, Q_STATE_CAST(&ConsoleAO_initial));
    QTimeEvt_ctorX(&me->pollEvt, &me->super, TIMEOUT_SIG, 0U);
}

static QState ConsoleAO_initial(ConsoleAO * const me, void const * const par)
{
    Q_UNUSED_PAR(par);
    return Q_TRAN(&ConsoleAO_active);
}

static QState ConsoleAO_active(ConsoleAO * const me, QEvt const * const e)
{
    switch (e->sig) {
        case Q_ENTRY_SIG: {
            QTimeEvt_armX(&me->pollEvt, MS_TO_TICKS(5U), MS_TO_TICKS(5U));
            return Q_HANDLED();
        }
        case Q_EXIT_SIG: {
            (void)QTimeEvt_disarm(&me->pollEvt);
            return Q_HANDLED();
        }
        case UART_RX_LINE_SIG:
        case TIMEOUT_SIG: {
            CliService_Process();
            return Q_HANDLED();
        }
        case LOG_PRINT_SIG: {
            TextMsgEvt const * const msg = Q_EVT_CAST(TextMsgEvt);
            DiagUART_Printf("%s", msg->text);
            return Q_HANDLED();
        }
        case CLI_REPLY_SIG: {
            CliService_OnStorageReply();
            CliService_Process();
            return Q_HANDLED();
        }
        default: {
            return Q_SUPER(&QHsm_top);
        }
    }
}
