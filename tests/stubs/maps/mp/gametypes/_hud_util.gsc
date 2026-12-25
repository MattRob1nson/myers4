// Stand-in for the stock HUD helpers.

createFontString( font, fontScale )
{
	elem = newClientHudElem( self );
	elem.font = font;
	elem.fontscale = fontScale;
	return elem;
}

createServerFontString( font, fontScale, team )
{
	elem = newHudElem();
	elem.font = font;
	elem.fontscale = fontScale;
	return elem;
}

setPoint( point, relativePoint, xOffset, yOffset, moveTime )
{
	self.x = xOffset;
	self.y = yOffset;
}
