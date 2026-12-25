// Stand-in for Bot Warfare's BotFreezeControls.

BotFreezeControls( what )
{
	self.bot.isfrozen = what;
	if ( what )
		self notify( "kill_goal" );
}
