import os
import sqlite3
from datetime import datetime, date
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler
import logging
from apscheduler.schedulers.background import BackgroundScheduler
# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize Slack app
app = App(token="")

# Database setup
def init_database():
    """Initialize SQLite database for coffee tracking"""
    conn = sqlite3.connect('coffee_tracker.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS coffee_consumption (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            username TEXT NOT NULL,
            date DATE NOT NULL,
            coffee_count INTEGER NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, date)
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS daily_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message_ts TEXT UNIQUE NOT NULL,
            channel_id TEXT NOT NULL,
            date DATE NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    conn.commit()
    conn.close()
    logger.info("Database initialized successfully")

def store_daily_message(message_ts, channel_id):
    """Store daily message information"""
    conn = sqlite3.connect('coffee_tracker.db')
    cursor = conn.cursor()
    
    today = date.today()
    
    try:
        cursor.execute('''
            INSERT OR REPLACE INTO daily_messages (message_ts, channel_id, date)
            VALUES (?, ?, ?)
        ''', (message_ts, channel_id, today))
        conn.commit()
        logger.info(f"Stored daily message: {message_ts}")
    except Exception as e:
        logger.error(f"Error storing daily message: {e}")
    finally:
        conn.close()

def update_coffee_count(user_id, username, coffee_count):
    """Update or insert coffee consumption for a user for today"""
    conn = sqlite3.connect('coffee_tracker.db')
    cursor = conn.cursor()
    
    today = date.today()
    
    try:
        cursor.execute('''
            INSERT OR REPLACE INTO coffee_consumption 
            (user_id, username, date, coffee_count)
            VALUES (?, ?, ?, ?)
        ''', (user_id, username, today, coffee_count))
        
        conn.commit()
        logger.info(f"Updated coffee count for {username}: {coffee_count} cups")
        return True
    except Exception as e:
        logger.error(f"Error updating coffee count: {e}")
        return False
    finally:
        conn.close()

def get_coffee_count(user_id, target_date=None):
    """Get coffee count for a user on a specific date (default: today)"""
    conn = sqlite3.connect('coffee_tracker.db')
    cursor = conn.cursor()
    
    if target_date is None:
        target_date = date.today()
    
    try:
        cursor.execute('''
            SELECT coffee_count FROM coffee_consumption
            WHERE user_id = ? AND date = ?
        ''', (user_id, target_date))
        
        result = cursor.fetchone()
        return result[0] if result else 0
    except Exception as e:
        logger.error(f"Error getting coffee count: {e}")
        return 0
    finally:
        conn.close()

def is_daily_message(message_ts):
    """Check if a message is registered as a daily coffee tracking message"""
    conn = sqlite3.connect('coffee_tracker.db')
    cursor = conn.cursor()
    
    try:
        cursor.execute('''
            SELECT 1 FROM daily_messages WHERE message_ts = ?
        ''', (message_ts,))
        return cursor.fetchone() is not None
    except Exception as e:
        logger.error(f"Error checking daily message: {e}")
        return False
    finally:
        conn.close()

# Coffee emoji mapping
NUMBER_EMOJIS = {
    'one': 1,
    'two': 2,
    'three': 3,
    'four': 4,
    'five': 5,
    'six': 6,
    'seven': 7,
    'eight': 8,
    'nine': 9
}

@app.event("reaction_added")
def handle_reaction_added(event, client, logger):
    """Handle when someone adds a coffee reaction"""
    reaction = event['reaction']
    user_id = event['user']
    message_ts = event['item']['ts']
    
    # Check if it's a coffee-related emoji and on a daily message
    if reaction in NUMBER_EMOJIS and is_daily_message(message_ts):
        try:
            user_info = client.users_info(user=user_id)
            user_data = user_info['user']
                
            # Try different name fields, with fallbacks
            username = (
                user_data.get('display_name') or 
                user_data.get('real_name') or 
                user_data.get('name') or 
                f"User_{user_id[-8:]}"
             )
                
            print(f"Got username: {username}")
            
            # Get current coffee count and increment
            current_count = get_coffee_count(user_id)
            new_count = current_count + NUMBER_EMOJIS[reaction]
            
            # Update database
            if update_coffee_count(user_id, username, new_count):
                logger.info(f"{username} now has {new_count} coffee(s) today")
        
        except Exception as e:
            logger.error(f"Error handling reaction_added: {e}")

@app.event("reaction_removed")
def handle_reaction_removed(event, client, logger):
    """Handle when someone removes a coffee reaction"""
    reaction = event['reaction']
    user_id = event['user']
    message_ts = event['item']['ts']
    
    # Check if it's a coffee-related emoji and on a daily message
    if reaction in NUMBER_EMOJIS and is_daily_message(message_ts):
        try:
            user_info = client.users_info(user=user_id)
            user_data = user_info['user']
            
            # Try different name fields, with fallbacks
            username = (
                user_data.get('display_name') or 
                user_data.get('real_name') or 
                user_data.get('name') or 
                f"User_{user_id[-8:]}"
            )
            
            print(f"Got username: {username}")

            
            # Get current coffee count and decrement (minimum 0)
            current_count = get_coffee_count(user_id)
            new_count = max(0, current_count - NUMBER_EMOJIS[reaction])
            
            # Update database
            if update_coffee_count(user_id, username, new_count):
                logger.info(f"{username} now has {new_count} coffee(s) today")
        
        except Exception as e:
            logger.error(f"Error handling reaction_removed: {e}")

@app.command("/coffee-stats")
def show_coffee_stats(ack, respond, command):
    """Show coffee consumption statistics"""
    ack()
    
    try:
        conn = sqlite3.connect('coffee_tracker.db')
        cursor = conn.cursor()
        
        today = date.today()
        
        # Simple way to get this week's start (Monday)
        # today.weekday() returns 0=Monday, 1=Tuesday, etc.
        days_since_monday = today.weekday()
        
        # Calculate week start by subtracting days
        week_start_year = today.year
        week_start_month = today.month  
        week_start_day = today.day - days_since_monday
        
        # Handle month boundary (simple approach)
        if week_start_day <= 0:
            # Just use 7 days ago as approximation
            import datetime
            week_start = today - datetime.timedelta(days=7)
        else:
            week_start = date(week_start_year, week_start_month, week_start_day)
        
        print(f"Today: {today}, Week start: {week_start}")
        
        # Get today's coffee consumption
        cursor.execute('''
            SELECT username, coffee_count 
            FROM coffee_consumption 
            WHERE date = ? AND coffee_count > 0
            ORDER BY coffee_count DESC, username
        ''', (today,))
        
        today_results = cursor.fetchall()
        
        # Get this week's coffee consumption
        cursor.execute('''
            SELECT username, SUM(coffee_count) as weekly_total
            FROM coffee_consumption 
            WHERE date >= ? AND date <= ? AND coffee_count > 0
            GROUP BY username
            ORDER BY weekly_total DESC, username
        ''', (week_start, today))
        
        weekly_results = cursor.fetchall()
        
        # Get all-time team stats
        cursor.execute('''
            SELECT 
                COUNT(DISTINCT username) as total_users,
                COUNT(*) as total_entries,
                SUM(coffee_count) as total_cups_ever,
                AVG(coffee_count) as overall_avg,
                MAX(coffee_count) as record_day,
                COUNT(DISTINCT date) as days_tracked
            FROM coffee_consumption 
            WHERE coffee_count > 0
        ''', ())
        
        all_time_stats = cursor.fetchone()
        total_users, total_entries, total_cups_ever, overall_avg, record_day, days_tracked = all_time_stats
        
        # Get top performers all-time
        cursor.execute('''
            SELECT username, SUM(coffee_count) as lifetime_total, AVG(coffee_count) as user_avg
            FROM coffee_consumption 
            WHERE coffee_count > 0
            GROUP BY username
            ORDER BY lifetime_total DESC
            LIMIT 5
        ''', ())
        
        top_performers = cursor.fetchall()
        
        # Build response message
        message = "☕ *Team Coffee Consumption Report* ☕\n\n"
        
        # TODAY'S STATS
        message += "📅 *Today's Consumption:*\n"
        if today_results:
            today_total = 0
            for username, count in today_results:
                coffee_emoji = "☕" * min(count, 10)
                if count > 10:
                    coffee_emoji += f" (+{count-10} more)"
                    
                # Add number emoji for visual reference
                number_emojis = {1: "1️⃣", 2: "2️⃣", 3: "3️⃣", 4: "4️⃣", 5: "5️⃣", 
                                6: "6️⃣", 7: "7️⃣", 8: "8️⃣", 9: "9️⃣"}
                number_display = number_emojis.get(count, f"{count}️⃣")
                
                message += f"• *{username}*: {number_display} {count} cup{'s' if count != 1 else ''} {coffee_emoji}\n"
                today_total += count
            
            message += f"*Today's Total*: {today_total} cups ☕\n\n"
        else:
            message += "No coffee recorded for today yet! ☕\n\n"
        
        # WEEKLY STATS  
        message += f"📊 *This Week's Consumption* ({week_start.strftime('%m/%d')} - {today.strftime('%m/%d')}):\n"
        if weekly_results:
            weekly_total_all = 0
            for username, weekly_total in weekly_results:
                coffee_emoji = "☕" * min(weekly_total, 15)
                if weekly_total > 15:
                    coffee_emoji += f" (+{weekly_total-15} more)"
                
                # Calculate daily average for this week
                days_in_week = (today - week_start).days + 1
                week_avg = round(weekly_total / days_in_week, 1)
                
                message += f"• *{username}*: {weekly_total} cups {coffee_emoji} (avg: {week_avg}/day)\n"
                weekly_total_all += weekly_total
            
            # Weekly summary
            days_in_week = (today - week_start).days + 1
            team_week_avg = round(weekly_total_all / days_in_week, 1)
            message += f"*Week's Total*: {weekly_total_all} cups ☕ (avg: {team_week_avg}/day)\n\n"
        else:
            message += "No coffee recorded this week yet! ☕\n\n"
        
        # ALL-TIME TEAM STATS
        message += "🏆 *All-Time Team Stats:*\n"
        if total_cups_ever and total_users:
            # Total consumption with visual
            total_coffee_emoji = "☕" * min(int(total_cups_ever), 25)
            if total_cups_ever > 25:
                total_coffee_emoji += f" (+{int(total_cups_ever)-25} more)"
            
            message += f"• *Total Cups Consumed*: {int(total_cups_ever)} {total_coffee_emoji}\n"
            message += f"• *Active Coffee Drinkers*: {total_users} people\n"
            message += f"• *Days Tracked*: {days_tracked} days\n"
            message += f"• *Team Daily Average*: {overall_avg:.1f} cups/day\n"
            message += f"• *Single Day Record*: {record_day} cups 🏆\n"
            
            # Estimate total caffeine (assuming ~95mg per cup)
            total_caffeine = int(total_cups_ever * 95)
            message += f"• *Total Caffeine*: ~{total_caffeine:,}mg ⚡\n\n"
            
            # TOP PERFORMERS
            message += "🥇 *Top Coffee Drinkers (All-Time):*\n"
            medals = ["🥇", "🥈", "🥉", "🏅", "⭐"]
            for i, (username, lifetime_total, user_avg) in enumerate(top_performers):
                medal = medals[i] if i < len(medals) else "•"
                coffee_emoji = "☕" * min(int(lifetime_total), 10)
                if lifetime_total > 10:
                    coffee_emoji += f" (+{int(lifetime_total)-10} more)"
                
                message += f"{medal} *{username}*: {int(lifetime_total)} cups {coffee_emoji} (avg: {user_avg:.1f}/day)\n"
        
        respond(message)
        
    except Exception as e:
        logger.error(f"Error showing stats: {e}")
        print(f"Stats error: {e}")
        respond("Sorry, there was an error retrieving the statistics.")
    finally:
        conn.close()


@app.command("/coffee-history")
def show_coffee_history(ack, respond, command):
    """Show coffee consumption history for the requesting user"""
    ack()
    
    try:
        user_id = command['user_id']
        
        conn = sqlite3.connect('coffee_tracker.db')
        cursor = conn.cursor()
        
        # Get user's name
        try:
            # Get username from database (most recent entry)
            cursor.execute('''
                SELECT username FROM coffee_consumption 
                WHERE user_id = ? 
                ORDER BY timestamp DESC 
                LIMIT 1
            ''', (user_id,))
            username_result = cursor.fetchone()
            username = username_result[0] if username_result else f"User_{user_id[-8:]}"
        except:
            username = f"User_{user_id[-8:]}"
        
        today = date.today()
        
        # Calculate this week's start (Monday)
        days_since_monday = today.weekday()  # 0=Monday, 1=Tuesday, etc.
        
        # Simple week calculation
        week_start_day = today.day - days_since_monday
        if week_start_day <= 0:
            # If we go to previous month, just use last 7 days
            import datetime
            week_start = today - datetime.timedelta(days=days_since_monday)
        else:
            week_start = date(today.year, today.month, week_start_day)
        
        print(f"Week calculation: today={today}, days_since_monday={days_since_monday}, week_start={week_start}")
        
        # Get this week's consumption day by day
        cursor.execute('''
            SELECT date, coffee_count 
            FROM coffee_consumption 
            WHERE user_id = ? AND date >= ? AND date <= ? 
            ORDER BY date DESC
        ''', (user_id, week_start, today))
        
        week_results = cursor.fetchall()
        
        # Get this week's total
        cursor.execute('''
            SELECT 
                COUNT(*) as days_this_week,
                SUM(coffee_count) as week_total,
                AVG(coffee_count) as week_avg,
                MAX(coffee_count) as week_max
            FROM coffee_consumption 
            WHERE user_id = ? AND date >= ? AND date <= ? AND coffee_count > 0
        ''', (user_id, week_start, today))
        
        week_stats = cursor.fetchone()
        days_this_week, week_total, week_avg, week_max = week_stats
        
        # Get all-time stats for this user
        cursor.execute('''
            SELECT 
                COUNT(*) as days_tracked,
                SUM(coffee_count) as total_cups,
                AVG(coffee_count) as avg_per_day,
                MAX(coffee_count) as max_day,
                MIN(coffee_count) as min_day
            FROM coffee_consumption 
            WHERE user_id = ? AND coffee_count > 0
        ''', (user_id,))
        
        stats_result = cursor.fetchone()
        days_tracked, total_cups, avg_per_day, max_day, min_day = stats_result
        
        if not week_results and not total_cups:
            respond("You haven't tracked any coffee consumption yet! Start by reacting to today's coffee message ☕")
            return
        
        # Build response message
        message = f"☕ *{username}'s Coffee History* ☕\n\n"
        
        # THIS WEEK'S CONSUMPTION
        message += f"📅 *This Week ({week_start.strftime('%m/%d')} - {today.strftime('%m/%d')}):*\n"
        
        if week_results:
            for date_str, count in week_results:
                coffee_emoji = "☕" * min(count, 10)
                if count > 10:
                    coffee_emoji += f" (+{count-10} more)"
                    
                # Add number emoji for visual reference
                number_emojis = {1: "1️⃣", 2: "2️⃣", 3: "3️⃣", 4: "4️⃣", 5: "5️⃣", 
                                6: "6️⃣", 7: "7️⃣", 8: "8️⃣", 9: "9️⃣"}
                number_display = number_emojis.get(count, f"{count}️⃣")
                
                # Format date nicely
                try:
                    from datetime import datetime
                    date_obj = datetime.strptime(date_str, '%Y-%m-%d').date()
                    
                    # Get day name
                    day_names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
                    day_name = day_names[date_obj.weekday()]
                    formatted_date = f"{day_name} {date_obj.strftime('%m/%d')}"
                    
                    # Check if it's today
                    if date_obj == today:
                        formatted_date += " (Today)"
                        
                except:
                    formatted_date = date_str
                
                message += f"• {formatted_date}: {number_display} {count} cup{'s' if count != 1 else ''} {coffee_emoji}\n"
            
            # Week summary
            if week_total and week_total > 0:
                week_coffee_emoji = "☕" * min(int(week_total), 15)
                if week_total > 15:
                    week_coffee_emoji += f" (+{int(week_total)-15} more)"
                    
                message += f"\n*This Week's Total*: {int(week_total)} cups {week_coffee_emoji}\n"
                message += f"*This Week's Average*: {week_avg:.1f} cups/day\n"
                if week_max:
                    message += f"*Best Day This Week*: {week_max} cups 🌟\n"
        else:
            message += "No coffee recorded this week yet! ☕\n"
        
        # ALL-TIME STATS
        message += f"\n📊 *All-Time Stats:*\n"
        
        if total_cups and days_tracked:
            # Total consumption
            total_coffee_emoji = "☕" * min(int(total_cups), 20)
            if total_cups > 20:
                total_coffee_emoji += f" (+{int(total_cups)-20} more)"
            
            message += f"• *Total Cups*: {int(total_cups)} {total_coffee_emoji}\n"
            message += f"• *Days Tracked*: {days_tracked} days\n"
            message += f"• *Daily Average*: {avg_per_day:.1f} cups/day\n"
            message += f"• *Personal Record*: {max_day} cups 🏆\n"
            
            # Fun stats
            if avg_per_day >= 4:
                message += f"• *Status*: Coffee Addict! ☕⚡\n"
            elif avg_per_day >= 3:
                message += f"• *Status*: Coffee Enthusiast! ☕🔥\n"
            elif avg_per_day >= 2:
                message += f"• *Status*: Regular Coffee Drinker ☕\n"
            else:
                message += f"• *Status*: Casual Sipper ☕\n"
        
        respond(message)
        
    except Exception as e:
        logger.error(f"Error showing history: {e}")
        print(f"History error: {e}")
        respond("Sorry, there was an error retrieving your history.")
    finally:
        conn.close()


# Get all channels the bot is part of
def get_bot_channels(client):
    """Fetch a list of all channels where the bot is a member."""
    channels = []
    cursor = None

    try:
        while True:
            response = client.conversations_list(
                types="public_channel,private_channel",
                exclude_archived=True,
                limit=2000,
                cursor=cursor
            )

            for channel in response['channels']:
                # Only include channels where bot is a member
                if channel.get('is_member', False):
                    channels.append(channel['id'])

            cursor = response.get('response_metadata', {}).get('next_cursor')
            if not cursor:
                break

    except Exception as e:
        logging.error(f"Error fetching channels: {e}")

    logging.info(f"Bot is a member of {len(channels)} channels.")
    return channels


# Function to post the daily message to each channel
def post_daily_coffee_message(client):
    channels = get_bot_channels(client)
    if not channels:
        logging.warning("No channels found where the bot is a member.")
        return

    for channel_id in channels:
        try:
            result = client.chat_postMessage(
                channel=channel_id,
                text="☕ Daily Coffee Tracker ☕\n\nClick the number that matches how many cups of coffee you've had today!",
                blocks=[
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": "☕ *Daily Coffee Tracker* ☕\n\nClick the number that matches how many cups of coffee you've had today!"
                        }
                    },
                    {
                        "type": "context",
                        "elements": [
                            {
                                "type": "mrkdwn",
                                "text": "1️⃣ = 1 cup  |  2️⃣ = 2 cups  |  3️⃣ = 3 cups  |  etc... if you had more than 9 cups, just add multiple reactions! If you make a mistake, just remove the reaction. Use /coffee-stats to see team stats and /coffee-history to see your personal history."
                            }
                        ]
                    }
                ]
            )

            message_ts = result['ts']
            store_daily_message(message_ts, channel_id)

            # Add number emoji reactions
            number_reactions = ['one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine']
            for emoji in number_reactions:
                try:
                    client.reactions_add(
                        channel=channel_id,
                        timestamp=message_ts,
                        name=emoji
                    )
                except Exception as e:
                    logging.error(f"Error adding reaction {emoji} to channel {channel_id}: {e}")

            logging.info(f"Daily coffee message posted successfully in {channel_id}")

        except Exception as e:
            logging.error(f"Failed to post daily message to {channel_id}: {e}")


# Schedule the job to run every day
def schedule_daily_job(client):
    scheduler = BackgroundScheduler()

    # Run every day at 8:00 AM
    scheduler.add_job(
        post_daily_coffee_message,
        trigger='cron',
        hour=12,
        minute=48,
        args=[client],
        id='daily_coffee_job'
    )

    scheduler.start()


# Example integration in your Slack bot
if __name__ == "__main__":

    init_database()
    logging.basicConfig(level=logging.INFO)

    schedule_daily_job(app.client)
    handler = SocketModeHandler(app, "")
    handler.start()
    # Start the scheduler

    # Start Slack Bolt app
    app.start(port=3000)

