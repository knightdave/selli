package org.joinmastodon.android.utils;

import static org.junit.Assert.*;

import org.joinmastodon.android.model.Instance;
import org.junit.Test;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;

public class MediaAttachmentMimeTypesTest{
	private static final String[] DEFAULT_PICKER_TYPES={"image/*", "video/*"};
	private static final String[] DEFAULT_KEYBOARD_TYPES={"image/jpeg", "image/gif", "image/png", "video/mp4"};

	/** What Pleroma 2.10 declares in configuration.media_attachments.supported_mime_types. */
	private static Instance generic(){
		return withTypes("application/octet-stream");
	}

	private static Instance withTypes(String... types){
		return withList(Arrays.asList(types));
	}

	private static Instance withList(List<String> supportedMimeTypes){
		Instance instance=new Instance();
		instance.configuration=new Instance.Configuration();
		instance.configuration.mediaAttachments=new Instance.MediaAttachmentsConfiguration();
		instance.configuration.mediaAttachments.supportedMimeTypes=supportedMimeTypes;
		return instance;
	}

	@Test
	public void genericDeclarationAllowsJpegAndPng(){
		Instance instance=generic();
		// The check before this fix: exact membership in the declared list, which refused both.
		assertFalse(instance.configuration.mediaAttachments.supportedMimeTypes.contains("image/jpeg"));
		assertFalse(instance.configuration.mediaAttachments.supportedMimeTypes.contains("image/png"));

		assertNull(MediaAttachmentMimeTypes.getDeclaredMimeTypes(instance));
		assertTrue(MediaAttachmentMimeTypes.isAllowed(instance, "image/jpeg"));
		assertTrue(MediaAttachmentMimeTypes.isAllowed(instance, "image/png"));
	}

	@Test
	public void genericDeclarationOffersDefaultsForSelection(){
		assertArrayEquals(DEFAULT_PICKER_TYPES, MediaAttachmentMimeTypes.getPickerMimeTypes(generic()));
		assertArrayEquals(DEFAULT_KEYBOARD_TYPES, MediaAttachmentMimeTypes.getKeyboardMimeTypes(generic()));
	}

	@Test
	public void genericDeclarationIsRecognizedLoosely(){
		for(Instance instance:List.of(
				withTypes(" Application/Octet-Stream "),
				withTypes("application/octet-stream", "application/octet-stream"),
				withTypes("application/octet-stream", "", null))){
			assertNull(MediaAttachmentMimeTypes.getDeclaredMimeTypes(instance));
			assertTrue(MediaAttachmentMimeTypes.isAllowed(instance, "image/jpeg"));
		}
	}

	@Test
	public void explicitListRejectsMismatch(){
		Instance instance=withTypes("image/png", "video/mp4");
		assertEquals(List.of("image/png", "video/mp4"), MediaAttachmentMimeTypes.getDeclaredMimeTypes(instance));
		assertFalse(MediaAttachmentMimeTypes.isAllowed(instance, "image/jpeg"));
		assertTrue(MediaAttachmentMimeTypes.isAllowed(instance, "image/png"));
		assertTrue(MediaAttachmentMimeTypes.isAllowed(instance, "video/mp4"));
		assertArrayEquals(new String[]{"image/png", "video/mp4"}, MediaAttachmentMimeTypes.getPickerMimeTypes(instance));
		assertArrayEquals(new String[]{"image/png", "video/mp4"}, MediaAttachmentMimeTypes.getKeyboardMimeTypes(instance));
	}

	@Test
	public void explicitListKeepsExactMembership(){
		Instance instance=withTypes("image/jpeg");
		assertFalse(MediaAttachmentMimeTypes.isAllowed(instance, "image/png"));
		assertFalse(MediaAttachmentMimeTypes.isAllowed(instance, "image/*"));
		assertFalse(MediaAttachmentMimeTypes.isAllowed(instance, "IMAGE/JPEG"));
	}

	@Test
	public void genericTypeAmongOthersIsAnExplicitList(){
		Instance instance=withTypes("application/octet-stream", "image/png");
		assertEquals(List.of("application/octet-stream", "image/png"), MediaAttachmentMimeTypes.getDeclaredMimeTypes(instance));
		assertFalse(MediaAttachmentMimeTypes.isAllowed(instance, "image/jpeg"));
		assertTrue(MediaAttachmentMimeTypes.isAllowed(instance, "image/png"));
		assertTrue(MediaAttachmentMimeTypes.isAllowed(instance, "application/octet-stream"));
	}

	@Test
	public void missingOrEmptyMetadataIsNoDeclaration(){
		Instance noConfiguration=new Instance();
		Instance noMediaConfiguration=new Instance();
		noMediaConfiguration.configuration=new Instance.Configuration();
		for(Instance instance:Arrays.asList(null, noConfiguration, noMediaConfiguration, withList(null),
				withList(Collections.emptyList()), withTypes("", " "), withList(Collections.singletonList(null)))){
			assertNull(MediaAttachmentMimeTypes.getDeclaredMimeTypes(instance));
			assertTrue(MediaAttachmentMimeTypes.isAllowed(instance, "image/jpeg"));
			assertTrue(MediaAttachmentMimeTypes.isAllowed(instance, "image/png"));
			assertArrayEquals(DEFAULT_PICKER_TYPES, MediaAttachmentMimeTypes.getPickerMimeTypes(instance));
			assertArrayEquals(DEFAULT_KEYBOARD_TYPES, MediaAttachmentMimeTypes.getKeyboardMimeTypes(instance));
		}
	}

	@Test
	public void fileWithoutTypeIsNeverAllowed(){
		for(Instance instance:Arrays.asList(null, withList(null), generic(), withTypes("image/png"))){
			assertFalse(MediaAttachmentMimeTypes.isAllowed(instance, null));
			assertFalse(MediaAttachmentMimeTypes.isAllowed(instance, ""));
			assertFalse(MediaAttachmentMimeTypes.isAllowed(instance, " "));
		}
	}

	@Test
	public void unknownTypeFollowsDeclaration(){
		// Without a usable declaration the server decides, as it did for a missing list before this fix.
		assertTrue(MediaAttachmentMimeTypes.isAllowed(generic(), "application/x-example"));
		assertTrue(MediaAttachmentMimeTypes.isAllowed(withList(null), "application/x-example"));
		assertTrue(MediaAttachmentMimeTypes.isAllowed(generic(), "application/octet-stream"));
		assertFalse(MediaAttachmentMimeTypes.isAllowed(withTypes("image/png", "video/mp4"), "application/x-example"));
		assertFalse(MediaAttachmentMimeTypes.isAllowed(withTypes("image/png", "video/mp4"), "application/octet-stream"));
	}

	@Test
	public void selectionDoesNotForwardBlankEntries(){
		Instance instance=withTypes("image/png", "", null, "video/mp4");
		assertArrayEquals(new String[]{"image/png", "video/mp4"}, MediaAttachmentMimeTypes.getPickerMimeTypes(instance));
		assertArrayEquals(new String[]{"image/png", "video/mp4"}, MediaAttachmentMimeTypes.getKeyboardMimeTypes(instance));
	}

	@Test
	public void returnedDefaultsAreCopies(){
		MediaAttachmentMimeTypes.getPickerMimeTypes(null)[0]="application/octet-stream";
		MediaAttachmentMimeTypes.getKeyboardMimeTypes(null)[0]="application/octet-stream";
		assertArrayEquals(DEFAULT_PICKER_TYPES, MediaAttachmentMimeTypes.getPickerMimeTypes(null));
		assertArrayEquals(DEFAULT_KEYBOARD_TYPES, MediaAttachmentMimeTypes.getKeyboardMimeTypes(null));
	}
}
