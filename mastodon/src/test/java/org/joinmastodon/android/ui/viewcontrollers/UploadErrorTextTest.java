package org.joinmastodon.android.ui.viewcontrollers;

import static org.junit.Assert.assertEquals;

import org.joinmastodon.android.api.MastodonErrorResponse;
import org.junit.Test;

import java.io.IOException;
import java.net.SocketTimeoutException;
import java.net.UnknownHostException;

public class UploadErrorTextTest{
	private static String text(String error, int httpStatus, Throwable exception){
		return ComposeMediaViewController.getUploadErrorText(new MastodonErrorResponse(error, httpStatus, exception));
	}

	@Test
	public void serverMessageKeepsItsStatus(){
		assertEquals("File is too large (HTTP 413)", text("File is too large", 413, null));
		assertEquals("Validation failed (HTTP 422)", text("Validation failed", 422, null));
	}

	@Test
	public void errorWithoutJsonBodyShowsTheStatus(){
		// The proxy's HTML page cannot be parsed, so the error is "<status> <reason phrase>"; HTTP/2 has no phrase.
		assertEquals("HTTP 413 Request Entity Too Large", text("413 Request Entity Too Large", 413, new IOException()));
		assertEquals("HTTP 413", text("413 ", 413, new IOException()));
		assertEquals("HTTP 502", text("", 502, null));
	}

	@Test
	public void connectionErrorShowsItsMessage(){
		assertEquals("timeout", text("timeout", 0, new SocketTimeoutException("timeout")));
		assertEquals("UnknownHostException", text(null, 0, new UnknownHostException()));
	}
}
