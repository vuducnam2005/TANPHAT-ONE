# Part of TANPHAT ONE. License LGPL-3 (see LICENSE of the Odoo distribution).
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Align existing room meetings with in-app notification policy and purge unsent meeting queue mails."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    cr.execute(
        """
        UPDATE calendar_event
           SET tp_in_app_meeting = TRUE
         WHERE (tp_room_id IS NOT NULL OR tp_invite_selection_json IS NOT NULL)
           AND (tp_in_app_meeting IS NOT TRUE)
        """
    )

    email_alarm_ids = env["calendar.alarm"].search([("alarm_type", "=", "email")]).ids
    if email_alarm_ids:
        cr.execute(
            """
            DELETE FROM calendar_alarm_calendar_event_rel rel
             USING calendar_event ev
             WHERE rel.calendar_event_id = ev.id
               AND (ev.tp_room_id IS NOT NULL OR ev.tp_in_app_meeting IS TRUE)
               AND rel.calendar_alarm_id = ANY(%s)
            """,
            [email_alarm_ids],
        )

    # Cancel strictly queued/unsent outgoing meeting emails for room/in-app calendar events
    cr.execute(
        """
        UPDATE mail_mail m
           SET state = 'cancel'
          FROM mail_message msg, calendar_event ev
         WHERE m.mail_message_id = msg.id
           AND msg.model = 'calendar.event'
           AND msg.res_id = ev.id
           AND (ev.tp_room_id IS NOT NULL OR ev.tp_in_app_meeting IS TRUE)
           AND m.state IN ('outgoing', 'exception')
        """
    )
    _logger.info("tp_personal_tools migration 20.0.2.4.0 completed: %s queued meeting emails cancelled.", cr.rowcount)
