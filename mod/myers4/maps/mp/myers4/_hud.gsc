// On-screen text. Elements are created once and text is only set when it changes,
// because every new string uses a config string.

init()
{
	level.m4.hud = level.m4.cfg.hud;
	if ( !level.m4.hud )
		return;

	level.m4.title = newText( maps\mp\gametypes\_hud_util::createServerFontString( "objective", 1.6 ), 8 );
	level.m4.banner = newText( maps\mp\gametypes\_hud_util::createServerFontString( "objective", 1.4 ), 60 );
	level.m4.timer = newText( maps\mp\gametypes\_hud_util::createServerFontString( "objective", 1.4 ), 80 );
	level.m4.title setLine( "Myers4" );
}

newText( elem, y )
{
	elem maps\mp\gametypes\_hud_util::setPoint( "TOP", "TOP", 0, y );
	elem.hidewheninmenu = true;
	elem.alpha = 0;
	elem.m4_text = "";
	return elem;
}

setLine( text )
{
	if ( self.m4_text == text )
		return;

	self.m4_text = text;
	self setText( text );
	self.alpha = 1;
	if ( text == "" )
		self.alpha = 0;
}

announce( text )
{
	if ( !level.m4.hud )
		return;

	level.m4.banner setLine( text );
	level.m4.timer.alpha = 0;
	for ( i = 0; i < level.players.size; i++ )
		level.players[i] showRole();
}

countdown( text, seconds )
{
	announce( text );
	if ( !level.m4.hud || seconds <= 0 )
		return;

	level.m4.timer setTenthsTimer( seconds );
	level.m4.timer.alpha = 1;
}

addPlayer()
{
	if ( !level.m4.hud )
		return;

	elem = self maps\mp\gametypes\_hud_util::createFontString( "objective", 1.4 );
	self.m4_hud = newText( elem, 30 );
	self showRole();
	self thread removeOnDisconnect( self.m4_hud );
}

removeOnDisconnect( elem )
{
	self waittill( "disconnect" );
	elem destroy();
}

showRole()
{
	if ( !isDefined( self.m4_hud ) )
		return;

	text = "";
	if ( self.m4_role == "hunter" )
		text = "You are Mike Myers";
	else if ( self.m4_role == "human" )
		text = "You are a Human";
	else if ( level.m4.phase != "IDLE" && !self maps\mp\myers4\_players::isHost() )
		text = "You will join the next round";

	self.m4_hud setLine( text );
}
